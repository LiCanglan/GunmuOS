package main

import (
	"bufio"
	"fmt"
	"io"
	"net"
	"strings"
	"time"
)

func printerTarget(addr string) bool {
	h, p, e := net.SplitHostPort(addr)
	if e != nil {
		return false
	}
	if p == "8883" && (h == "cn.mqtt.bambulab.com" || h == "us.mqtt.bambulab.com") {
		return true
	}
	ip := net.ParseIP(h)
	return ip.To4() != nil && ip.IsPrivate() && (p == "8883" || p == "6000")
}

// Only carry the printer's original stream. Authentication stays on the device.
func printer(c net.Conn) {
	defer c.Close()
	c.SetReadDeadline(time.Now().Add(12 * time.Second))
	r := bufio.NewReaderSize(c, 2048)
	line, e := r.ReadSlice('\n')
	if e != nil {
		return
	}
	fields := strings.Fields(string(line))
	if len(fields) != 3 || fields[0] != "CONNECT" || !printerTarget(fields[1]) {
		return
	}
	for i := 0; ; i++ {
		if i >= 32 {
			return
		}
		v, e := r.ReadSlice('\n')
		if e != nil {
			return
		}
		if string(v) == "\r\n" || string(v) == "\n" {
			break
		}
	}
	c.SetReadDeadline(time.Time{})
	out, e := net.DialTimeout("tcp4", fields[1], 6*time.Second)
	if e != nil {
		io.WriteString(c, "HTTP/1.1 502 Bad Gateway\r\n\r\n")
		return
	}
	defer out.Close()
	if _, e = io.WriteString(c, "HTTP/1.1 200 Connection Established\r\n\r\n"); e != nil {
		return
	}
	go func() { io.Copy(out, r); out.Close() }()
	io.Copy(c, out)
}

type pipe struct {
	buf     []byte
	dev     net.Conn
	cast    *CastService
	touched time.Time
	dead    bool
}

func (p *pipe) close() {
	if p.dev != nil {
		p.dev.Close()
	}
	if p.cast != nil {
		p.cast.Stop(nil)
	}
	p.dead = true
}

type plugins struct {
	extended     bool
	selected     *CastService
	mode, id     uint32
	pipes        map[uint32]*pipe
	mon          *PCMonCollector
	next         time.Time
	seq          uint16
	approved     chan bool
	okay, denied bool
}

func (s *plugins) close() {
	for _, p := range s.pipes {
		p.close()
	}
	if s.extended {
		switchScreen(false)
	}
	if s.mon != nil {
		s.mon.Close()
	}
	*s = plugins{}
}
func (s *plugins) poll(frame []byte) ([]byte, error) {
	if len(frame) < 20 || le.Uint32(frame) != gn2 {
		return nil, protocol
	}
	id, m, ch, credit := le.Uint32(frame[4:]), le.Uint32(frame[8:]), le.Uint32(frame[12:]), int(le.Uint32(frame[16:]))
	if m < 1 || m > 3 || id == 0 || len(frame) > 4116 || credit > 65536 {
		return nil, protocol
	}
	if id != s.id || m != s.mode {
		s.close()
		s.mode = m
		s.id = id
		s.pipes = map[uint32]*pipe{}
		switch m {
		case 1:
			setStatus("等待电脑确认投屏")
			s.approved = make(chan bool, 1)
			prefs := readPrefs()
			if prefs.Mode != "primary" && ownID() != "" {
				s.extended = true
				if e := switchScreen(true); e != nil {
					s.denied = true
					setStatus(e.Error())
					break
				}
				prefs.Mode = "extend"
			}
			for tries := 0; tries < 12; tries++ {
				s.selected = NewCastService()
				if s.selected.configure(prefs) {
					go func(reply chan bool, desc string) { reply <- confirmCast(desc) }(s.approved, s.selected.description())
					break
				}
				if tries == 11 || !s.extended {
					s.denied = true
					setStatus("未找到潮间带扩展屏")
					break
				}
				time.Sleep(75 * time.Millisecond)
			}
		case 2:
			setStatus("电脑性能监控")
			s.mon = NewPCMonCollector()
		case 3:
			setStatus("拓竹副屏")
		}
	}
	response := header(gn2, id, m, ch, 1)
	if m == 2 {
		if time.Now().After(s.next) {
			pkt := s.mon.Sample(s.seq)
			s.seq++
			b := EncodePCMonPacket(&pkt)
			s.next = time.Now().Add(500 * time.Millisecond)
			return append(response, b[:]...), nil
		}
		time.Sleep(40 * time.Millisecond)
		return response, nil
	}
	if ch == 0 {
		time.Sleep(10 * time.Millisecond)
		return response, nil
	}
	if m == 1 && !s.okay {
		select {
		case allow := <-s.approved:
			s.okay = allow
			s.denied = !allow
		default:
		}
		if !s.okay {
			response[16] = 0
			if s.denied {
				if s.extended {
					switchScreen(false)
					s.extended = false
				}
				response[16] = 2
				if s.selected != nil && len(s.selected.sources) > 0 {
					setStatus("请检查显示来源并重新打开副屏")
				}
			}
			time.Sleep(time.Millisecond * 40)
			return response, nil
		}
	}
	p := s.pipes[ch]
	if p == nil {
		for k, old := range s.pipes {
			if time.Since(old.touched) > 2*time.Second || m == 1 {
				old.close()
				delete(s.pipes, k)
			}
		}
		if len(s.pipes) > 3 {
			return nil, protocol
		}
		a, b := net.Pipe()
		p = &pipe{dev: a}
		s.pipes[ch] = p
		if m == 1 {
			setStatus("已授权 · 正在发送画面")
			p.cast = s.selected

			p.cast.Start(b, nil, nil)
		} else {
			go printer(b)
		}
	}
	p.touched = time.Now()
	if !p.dead && len(frame) > 20 {
		if m == 1 && len(frame) >= 28 && string(frame[20:22]) == "CK" && frame[22] == 65 {
			if frame[23] == 1 {
				setStatus("正在投屏 · H.264")
			} else {
				setStatus("正在投屏 · RGB565")
			}
		}
		p.dev.SetWriteDeadline(time.Now().Add(750 * time.Millisecond))
		if _, e := p.dev.Write(frame[20:]); e != nil {
			p.close()
		}
	}
	if !p.dead && credit > 0 {
		if p.buf == nil {
			p.buf = make([]byte, 20+24576)
		}
		data := p.buf[20 : 20+min(24576, credit)]
		timeout := 2 * time.Millisecond
		if m == 1 {
			timeout = 9 * time.Millisecond
		}
		p.dev.SetReadDeadline(time.Now().Add(timeout))
		n, e := p.dev.Read(data)
		if n > 0 {
			copy(p.buf[:20], response)
			return p.buf[:20+n], nil
		}
		if e != nil {
			if te, ok := e.(net.Error); !ok || !te.Timeout() {
				p.close()
			}
		}
	} else {
		time.Sleep(2 * time.Millisecond)
	}
	if p.dead {
		if s.extended {
			switchScreen(false)
			s.extended = false
		}
		response[16] = 2
	}
	return response, nil
}
func connect() error {
	if flashWaiting() || len(FindEPMDevicePaths()) != 1 {
		return protocol
	}
	c, e := OpenEPMClient()
	if e != nil {
		return e
	}
	defer c.Close()
	if e = c.Hello(); e != nil {
		return e
	}
	d, e := c.DevInfo()
	if e != nil {
		return e
	}
	switch strings.TrimSuffix(strings.Replace(d.Runtime, "Gunmu-", "INTERTIDAL-", 1), "-GN2") {
	case "INTERTIDAL-LX7P-EPAPP1-GMA11", "INTERTIDAL-P9P-EPAPP1-GMA11":
	default:
		return protocol
	}
	setStatus("通行证已连接 · " + d.Model)
	var session plugins
	defer session.close()
	var r relay
	defer r.close()
	var reply []byte
	last := time.Now().Add(-time.Minute)
	exchange := func(data []byte) ([]byte, error) {
		typ, b, e := c.roundtrip(78, data)
		if e != nil {
			return nil, e
		}
		if typ != 79 || len(b) < 20 {
			return nil, protocol
		}
		return b, nil
	}
	for !quitting.Load() {
		if session.id == 0 && time.Since(last) > time.Second && flashWaiting() {
			return fmt.Errorf("USB 已让给刷写器")
		}
		frame, e := exchange(reply)
		if e != nil {
			return e
		}
		reply = nil
		switch le.Uint32(frame) {
		case gn1:
			if session.id != 0 {
				session.close()
				setStatus("通行证已连接")
			}
			if le.Uint32(frame[4:]) == 0 {
				if time.Since(last) > 2*time.Second {
					r.close()
					setStatus("通行证已连接")
					time.Sleep(80 * time.Millisecond)
				} else {
					time.Sleep(3 * time.Millisecond)
				}
				continue
			}
			setStatus("哔哩哔哩 · USB 网络中继")
			if e = r.exchange(frame, func(p []byte) error { _, err := exchange(p); return err }); e != nil {
				return e
			}
			last = time.Now()
		case gn2:
			r.close()
			reply, e = session.poll(frame)
			if e != nil {
				return e
			}
		default:
			return protocol
		}
	}
	return nil
}
