package main

import (
	"bytes"
	"net/url"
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
	open := func(raw string) (stream, error) {
		calls++
		u, err := url.Parse(raw)
		if err != nil || u.Host != "api.ys7.com" || u.Path != "/DEMO" || u.User.Username() != "a@b" {
			t.Fatal("incorrect route")
		}
		return s, nil
	}
	err := run(strings.NewReader(`{"account":"a@b","password":"dummy","serial":"DEMO"}`+"\n"), &out, open)
	if err == nil || calls != 1 || s.closed != 1 || !bytes.Equal(out.Bytes(), []byte{5, 0, 0, 0, 4, 0, 0, 1, 2}) {
		t.Fatal("expected one video unit and close")
	}
}
func TestReject(t *testing.T) {
	for _, v := range []string{"{}", strings.Repeat("x", 9000), `{"account":"demo","password":"dummy","serial":"../bad"}`} {
		if run(strings.NewReader(v+"\n"), &bytes.Buffer{}, func(string) (stream, error) { t.Fatal("unexpected dial"); return nil, nil }) == nil {
			t.Fatal("accepted invalid request")
		}
	}
}
