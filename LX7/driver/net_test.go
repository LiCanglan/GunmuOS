package main

import (
	"bytes"
	"io"
	"net"
	"syscall"
	"testing"
	"unsafe"
)

func TestDriver(t *testing.T) {
	if unsafe.Sizeof(icon{}) != 976 {
		t.Fatal("tray ABI", unsafe.Sizeof(icon{}))
	}
	for dst, ok := range map[string]bool{"192.168.1.72:8883": true, "cn.mqtt.bambulab.com:8883": true, "127.0.0.1:80": false, "evil.example:6000": false, "10.0.0.1:21": false, "192.168.0.1:6000": true} {
		if printerTarget(dst) != ok {
			t.Fatal(dst)
		}
	}
	if allowedBili("api.bilibili.com.invalid") || !allowedBili("cdn.bilivideo.com") {
		t.Fatal("destination filter")
	}
}
func TestLocalStream(t *testing.T) {
	var s plugins
	defer s.close()
	a, b := net.Pipe()
	defer b.Close()
	s.id = 43
	s.mode = 1
	s.okay = true
	s.pipes = map[uint32]*pipe{4: {dev: a}}
	go func() { b.Write([]byte("abcdef")) }()
	r, e := s.poll(header(gn2, 43, 1, 4, 3))
	if e != nil || string(r[20:]) != "abc" {
		t.Fatal(e, r)
	}
	r, e = s.poll(header(gn2, 43, 1, 4, 3))
	if e != nil || string(r[20:]) != "def" {
		t.Fatal(e, r)
	}
	done := make(chan string, 1)
	go func() { k := make([]byte, 8); io.ReadFull(b, k); done <- string(k) }()
	_, e = s.poll(append(header(gn2, 43, 1, 4, 0), []byte("CK001234")...))
	if e != nil || <-done != "CK001234" {
		t.Fatal("control")
	}
	if _, e = s.poll(header(gn2, 43, 1, 4, 65537)); e == nil {
		t.Fatal("invalid frame accepted")
	}
}
func TestTwoPrinters(t *testing.T) {
	var s plugins
	defer s.close()
	for ch := uint32(1); ch <= 2; ch++ {
		h := header(gn2, 21, 3, ch, 16384)
		r, e := s.poll(h)
		if e != nil || r[16] != 1 {
			t.Fatal(e)
		}
		_, e = s.poll(append(h, []byte("CONNECT 127.0.0.1:80 HTTP/1.1\r\n\r\n")...))
		if e != nil {
			t.Fatal(e)
		}
	}
	if len(s.pipes) != 2 {
		t.Fatal("channels")
	}
}
func TestBili(t *testing.T) {
	a, b := net.Pipe()
	defer b.Close()
	x := relay{conn: a}
	defer x.close()
	go func() { b.Write([]byte("abcd")) }()
	var reply []byte
	send := func(p []byte) error { reply = p; return nil }
	if x.exchange(header(gn1, 9, 0, 4, 4), send) != nil || !bytes.Equal(reply[20:], []byte("abcd")) {
		t.Fatal(reply)
	}
	if x.exchange(header(gn1, 10, 0, 0, 5), send) != nil || x.conn != nil {
		t.Fatal("close")
	}
	if x.exchange([]byte{1}, send) == nil {
		t.Fatal("truncated")
	}
	if x.exchange(header(gn1, 42, 0, 0, 0), send) != nil || le.Uint32(reply[16:]) != 3 {
		t.Fatal("bad URL")
	}

}

func TestYieldUSB(t *testing.T) {
	if flashWaiting() {
		t.Skip("real flash request active")
	}
	h, other := create("GunmuFlashIO2")
	if h == 0 || other {
		t.Fatal("flash request")
	}
	ok := flashWaiting()
	syscall.CloseHandle(h)
	if !ok || flashWaiting() {
		t.Fatal("shared request event lifetime")
	}
}
