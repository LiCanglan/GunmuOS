package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

var le = binary.LittleEndian

const gn1 = 0x314e4d47
const gn2 = 0x324e4d47

var protocol = errors.New("潮间带网络帧无效")

func header(a, b, c, d, e uint32) []byte {
	p := make([]byte, 20)
	for i, v := range []uint32{a, b, c, d, e} {
		le.PutUint32(p[i*4:], v)
	}
	return p
}
func allowedBili(host string) bool {
	if host == "api.bilibili.com" || host == "passport.bilibili.com" || host == "comment.bilibili.com" {
		return true
	}
	for _, s := range []string{".bilivideo.com", ".bilivideo.cn", ".hdslb.com", ".biliimg.com", ".akamaized.net"} {
		if strings.HasSuffix(host, s) {
			return true
		}
	}
	return false
}
func dialBili(ctx context.Context, _, addr string) (net.Conn, error) {
	h, p, e := net.SplitHostPort(addr)
	if e != nil || p != "443" || !allowedBili(h) {
		return nil, protocol
	}
	ips, e := net.DefaultResolver.LookupIP(ctx, "ip4", h)
	if e != nil {
		return nil, e
	}
	for _, ip := range ips {
		if !ip.IsGlobalUnicast() || ip.IsPrivate() || ip.IsLoopback() {
			continue
		}
		c, e := (&net.Dialer{Timeout: 4 * time.Second}).DialContext(ctx, "tcp4", net.JoinHostPort(ip.String(), p))
		if e == nil {
			return c, nil
		}
	}
	return nil, protocol
}

type relay struct {
	conn       net.Conn
	stream     io.ReadCloser
	http       *http.Transport
	uri        string
	pos, total int
}

func (r *relay) close() {
	if r.conn != nil {
		r.conn.Close()
		r.conn = nil
	}
	if r.stream != nil {
		r.stream.Close()
		r.stream = nil
	}
	if r.http != nil {
		r.http.CloseIdleConnections()
	}
}
func (r *relay) tls(kind, cap int, b []byte) ([]byte, error) {
	switch kind {
	case 2:
		r.close()
		ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
		defer cancel()
		c, e := dialBili(ctx, "tcp", net.JoinHostPort(string(b), "443"))
		r.conn = c
		return nil, e
	case 5:
		r.close()
		return nil, nil
	}
	if r.conn == nil {
		return nil, protocol
	}
	r.conn.SetDeadline(time.Now().Add(7 * time.Second))
	if kind == 3 && len(b) > 0 && len(b) <= 6000 {
		_, e := r.conn.Write(b)
		return nil, e
	}
	if kind == 4 && cap > 0 && cap <= 16384 {
		data := make([]byte, cap)
		n, e := r.conn.Read(data)
		if e == io.EOF {
			e = nil
		}
		return data[:n], e
	}
	return nil, protocol
}
func (r *relay) fetch(b []byte, off, cap int, ranged bool) ([]byte, int, error) {
	fields := bytes.Split(b, []byte{0})
	if len(fields) != 3 || len(fields[2]) != 0 || cap <= 0 || cap > 1048576 || off > 0x7fffffff {
		return nil, 0, protocol
	}
	uri := string(fields[0])
	u, e := url.Parse(uri)
	if e != nil || u.Scheme != "https" || u.User != nil || !allowedBili(u.Hostname()) || u.Port() != "" && u.Port() != "443" {
		return nil, 0, protocol
	}
	if !ranged || r.stream == nil || uri != r.uri || off != r.pos {
		r.close()
		if r.http == nil {
			r.http = &http.Transport{DialContext: dialBili, TLSHandshakeTimeout: 6 * time.Second, ResponseHeaderTimeout: 8 * time.Second, DisableCompression: true}
		}
		req, e := http.NewRequest("GET", uri, nil)
		if e != nil {
			return nil, 0, e
		}
		req.Header.Set("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36")
		req.Header.Set("Referer", "https://www.bilibili.com/")
		req.Header.Set("Accept-Encoding", "identity")
		if strings.HasSuffix(u.Hostname(), ".bilibili.com") && len(fields[1]) > 0 {
			req.Header.Set("Cookie", string(fields[1]))
		}
		if ranged {
			req.Header.Set("Range", fmt.Sprintf("bytes=%d-", off))
		}
		resp, e := r.http.RoundTrip(req)
		if e != nil {
			return nil, 0, e
		}
		if !ranged {
			defer resp.Body.Close()
			if resp.StatusCode != 200 {
				return nil, 0, protocol
			}
			timer := time.AfterFunc(8*time.Second, func() { resp.Body.Close() })
			defer timer.Stop()
			data, e := io.ReadAll(io.LimitReader(resp.Body, int64(cap+1)))
			if len(data) == 0 || len(data) > cap {
				return nil, 0, protocol
			}
			return data, len(data), e
		}
		var first, last, total int
		_, e = fmt.Sscanf(resp.Header.Get("Content-Range"), "bytes %d-%d/%d", &first, &last, &total)
		if resp.StatusCode != 206 || e != nil || first != off || last < first || total <= last || total > 0x7fffffff {
			resp.Body.Close()
			return nil, 0, protocol
		}
		r.uri = uri
		r.pos = off
		r.total = total
		r.stream = resp.Body
	}
	if off >= r.total {
		return nil, 0, protocol
	}
	stream := r.stream
	timer := time.AfterFunc(8*time.Second, func() { stream.Close() })
	defer timer.Stop()
	data := make([]byte, min(cap, r.total-off))
	n, e := io.ReadFull(stream, data)
	r.pos += n
	return data, r.total, e
}
func (r *relay) exchange(p []byte, send func([]byte) error) error {
	if len(p) < 20 || le.Uint32(p) != gn1 {
		return protocol
	}
	id, off, cap, kind := le.Uint32(p[4:]), int(le.Uint32(p[8:])), int(le.Uint32(p[12:])), int(le.Uint32(p[16:]))
	if id == 0 {
		return nil
	}
	now := func() uint32 { return uint32(time.Now().Unix()) }
	if kind >= 2 {
		if len(p) != 20+off {
			return protocol
		}
		b, e := r.tls(kind, cap, p[20:])
		if e != nil {
			r.close()
			return send(header(id, 0, 0, now(), 1))
		}
		return send(append(header(id, 0, uint32(len(b)), now(), 0), b...))
	}
	data, n, e := r.fetch(p[20:], off, cap, kind == 1)
	if e != nil {
		r.close()
		return send(header(id, 0, 0, now(), 3))
	}
	for i := 0; i < len(data); i += 24576 {
		end := min(i+24576, len(data))
		var last uint32
		if end == len(data) {
			last = 1
		}
		if e = send(append(header(id, uint32(i), uint32(n), now(), last), data[i:end]...)); e != nil {
			return e
		}
	}
	return nil
}
