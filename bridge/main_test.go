package main

import (
	"bytes"
	"strings"
	"testing"
)

type fake struct{ count, closed int }

func (f *fake) close() { f.closed++ }
func (f *fake) next() (byte, []byte, error) {
	f.count++
	switch f.count {
	case 1:
		return 0, nil, nil
	case 2:
		return 5, []byte{0, 0, 1, 2}, nil
	default:
		return 0, nil, invalid
	}
}
func TestStream(t *testing.T) {
	var out bytes.Buffer
	s := &fake{}
	calls := 0
	open := func(r request) (stream, error) {
		calls++
		if r.Serial != "DEMO" || r.Session != "synthetic" {
			t.Fatal("incorrect route")
		}
		return s, nil
	}
	err := run(strings.NewReader(`{"session":"synthetic","serial":"DEMO"}`+"\n"), &out, open)
	if err == nil || calls != 1 || s.closed != 1 || !bytes.Equal(out.Bytes(), []byte{5, 0, 0, 0, 4, 0, 0, 1, 2}) {
		t.Fatal("expected one video unit and close")
	}
}
func TestReject(t *testing.T) {
	for _, v := range []string{"{}", strings.Repeat("x", 9000), `{"session":"synthetic","serial":"../bad"}`, `{"account":"demo","password":"dummy","serial":"DEMO"}`, `{"account":"demo","password":"dummy","serial":"../bad"}`} {
		if run(strings.NewReader(v+"\n"), &bytes.Buffer{}, func(request) (stream, error) { t.Fatal("unexpected dial"); return nil, nil }) == nil {
			t.Fatal("accepted invalid request")
		}
	}
}
