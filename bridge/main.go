// One request via stdin, bounded Annex-B units via stdout. No HTTP listener.
package main

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"net/url"
	"os"
	"regexp"
	"sync"
)

type request struct{ Account, Password, Serial string }
type stream interface {
	next() (byte, []byte, error)
	close()
}
type opener func(string) (stream, error)

var invalid = errors.New("invalid input or stream")
var serial = regexp.MustCompile("^[A-Za-z0-9_-]{1,64}$")

func run(input io.Reader, output io.Writer, open opener) error {
	reader := bufio.NewReaderSize(input, 8192)
	line, err := reader.ReadSlice('\n')
	var r request
	if err != nil || json.Unmarshal(line, &r) != nil || !serial.MatchString(r.Serial) || r.Account == "" || r.Password == "" {
		return invalid
	}
	u := url.URL{Scheme: "ezviz", Host: "api.ys7.com", User: url.UserPassword(r.Account, r.Password), Path: "/" + r.Serial, RawQuery: "channel=1&subtype=main"}
	s, err := open(u.String())
	if err != nil {
		return invalid
	}
	var once sync.Once
	release := func() { once.Do(s.close) }
	defer release()
	if input == os.Stdin {
		go func() { reader.ReadByte(); release() }()
	}
	for {
		codec, data, err := s.next()
		if err != nil {
			return invalid
		}
		if codec == 0 {
			continue
		}
		if (codec != 4 && codec != 5) || len(data) < 4 || len(data) > 4<<20 {
			return invalid
		}
		var header [5]byte
		header[0] = codec
		binary.BigEndian.PutUint32(header[1:], uint32(len(data)))
		if _, err = output.Write(header[:]); err != nil {
			return invalid
		}
		if _, err = output.Write(data); err != nil {
			return invalid
		}
	}
}

func main() {
	if run(os.Stdin, os.Stdout, dial) != nil {
		os.Exit(1)
	}
}
