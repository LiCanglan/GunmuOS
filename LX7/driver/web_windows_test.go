package main

import "testing"

func TestWebMode(t *testing.T) {
	if !browserPath("usb#vid_1d6b&pid_0203#EPASS-WEB-0203#{guid}") || browserPath("usb#vid_1d6b&pid_0203#EPASS-RTOS-0203#{guid}") {
		t.Fatal("USB role")
	}
}
