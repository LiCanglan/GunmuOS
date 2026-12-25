package main

import (
	"bytes"
	"errors"
	"testing"
)

func TestSlotRead(t *testing.T) {
	src := make([]byte, 6544456)
	for i := range src {
		src[i] = byte(i / 131071)
	}
	for mode := 0; mode < 4; mode++ {
		calls := 0
		b, e := readSlotA(src, func(off, n int) ([]byte, error) {
			calls++
			r := append([]byte{}, src[off:off+n]...)
			if calls == 3 {
				switch mode {
				case 1:
					return nil, errors.New("timeout")
				case 2:
					r[0]++
				case 3:
					r = r[:n-1]
				}
			}
			return r, nil
		}, func(i, n int) {
			if i != calls || n != 13 {
				t.Fatal(i, n)
			}
		})
		if mode == 0 {
			if e != nil || calls != 13 || !bytes.Equal(src, b) {
				t.Fatal(e)
			}
		} else if e == nil || calls != 3 {
			t.Fatal(mode)
		}
	}
}
