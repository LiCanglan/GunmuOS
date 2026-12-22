package main

type guid struct {
	Data1        uint32
	Data2, Data3 uint16
	Data4        [8]byte
}
