// One request via stdin, bounded Annex-B units via stdout. No HTTP listener.
package main

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"os"
	"regexp"
	"sync"
)

type request struct{ Session, Serial string }
type stream interface {
	next() (byte, []byte, error)
	close()
}
type opener func(request) (stream, error)

var invalid = errors.New("invalid input or stream")
var serial = regexp.MustCompile("^[A-Za-z0-9_-]{1,64}$")

func run(input io.Reader, output io.Writer, open opener) error {
	reader := bufio.NewReaderSize(input, 8192)
	line, err := reader.ReadSlice('\n')
	var r request
	if err != nil || json.Unmarshal(line, &r) != nil || !serial.MatchString(r.Serial) || r.Session == "" || len(r.Session) > 4096 {
		return invalid
	}
	for _, c := range r.Session {
		if c < 33 || c > 126 {
			return invalid
		}
	}
	s, err := open(r)
	clear(line)
	r.Session = ""
	if err != nil {
		return invalid
	}
	stage("waiting_video")
	var once sync.Once
	release := func() { once.Do(s.close) }
	defer release()
	if input == os.Stdin {
		go func() { reader.ReadByte(); release() }()
	}
	first := true
	for {
		codec, data, err := s.next()
		if err != nil {
			return invalid
		}
		if codec == 0 {
			continue
		}
		if (codec != 4 && codec != 5) || len(data) < 4 || len(data) > 4<<20 {
			stage("invalid_video")
			return invalid
		}
		if first {
			stage("video_read")
			first = false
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

func stage(name string) {
	_, _ = os.Stderr.WriteString("cb1/" + name + "\n")
}

func main() {
	stage("request")
	if run(os.Stdin, os.Stdout, dial) != nil {
		os.Exit(1)
	}
}
