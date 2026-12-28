package ezviz

import (
	"bytes"
	"encoding/json"
	"net/netip"
	"strconv"
	"strings"
)

type connectionData struct {
	address string
	port    int
	dynamic bool
}

// Match by exact serial only. A list must identify its own devices, even if
// there is just one row. Never merge fields from two records.
func selectConnection(body map[string]json.RawMessage, serial string) (json.RawMessage, string) {
	raw, ok := body["connectionInfos"]
	if !ok {
		raw = body["CONNECTION"]
	}
	raw = bytes.TrimSpace(raw)
	if len(raw) == 0 || string(raw) == "null" {
		return nil, "connection_section_missing"
	}
	if raw[0] == '[' {
		var rows []json.RawMessage
		if json.Unmarshal(raw, &rows) != nil {
			return nil, "connection_shape"
		}
		var found json.RawMessage
		for _, row := range rows {
			var tag struct{ DeviceSerial string }
			if json.Unmarshal(row, &tag) != nil || tag.DeviceSerial == "" {
				return nil, "connection_shape"
			}
			if tag.DeviceSerial != serial {
				continue
			}
			if found != nil {
				return nil, "connection_ambiguous"
			}
			found = row
		}
		if found == nil {
			return nil, "connection_target_missing"
		}
		return found, ""
	}
	var entries map[string]json.RawMessage
	if json.Unmarshal(raw, &entries) != nil {
		return nil, "connection_shape"
	}
	if len(entries[serial]) == 0 || string(entries[serial]) == "null" {
		return nil, "connection_target_missing"
	}
	return entries[serial], ""
}

func address(raw json.RawMessage) string {
	var value string
	if json.Unmarshal(raw, &value) != nil {
		return ""
	}
	ip, err := netip.ParseAddr(strings.TrimSpace(value))
	if err != nil || !ip.Unmap().Is4() || !ip.Unmap().IsGlobalUnicast() || ip.Unmap().IsPrivate() {
		return ""
	}
	return ip.Unmap().String()
}

func parseConnection(body map[string]json.RawMessage, serial string) (connectionData, string) {
	var out connectionData
	raw, problem := selectConnection(body, serial)
	if problem != "" {
		return out, problem
	}
	var row struct {
		DeviceSerial                string
		WanIP, NetIP, NetStreamPort json.RawMessage
		LocalIP, LocalStreamPort    json.RawMessage
	}
	if json.Unmarshal(raw, &row) != nil {
		return out, "connection_shape"
	}
	if row.DeviceSerial != "" && row.DeviceSerial != serial {
		return out, "connection_ambiguous"
	}
	out.address = address(row.WanIP)
	if out.address == "" {
		out.address = address(row.NetIP)
	}
	if out.address == "" {
		if len(row.WanIP)+len(row.NetIP) > 0 {
			return out, "connection_address_invalid"
		}
		if len(row.LocalIP)+len(row.LocalStreamPort) > 0 {
			return out, "connection_local_only"
		}
		return out, "connection_address_missing"
	}
	port := strings.TrimSpace(string(row.NetStreamPort))
	absent := port == "" || port == "null"
	if len(port) > 0 && port[0] == '"' {
		var value string
		if json.Unmarshal(row.NetStreamPort, &value) != nil {
			return out, "connection_port_invalid"
		}
		port = strings.TrimSpace(value)
	}
	if absent || port == "" {
		out.dynamic = true
		return out, ""
	}
	n, err := strconv.ParseUint(port, 10, 16)
	if err != nil {
		return out, "connection_port_invalid"
	}
	if n == 0 {
		return out, "connection_port_zero"
	}
	out.port = int(n)
	return out, ""
}
