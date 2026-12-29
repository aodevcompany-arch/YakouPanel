package reconciler

import "net/netip"

// publicDNSIPv4 translates only a private primary binding to the configured
// public IPv4. It never rewrites a secondary binding or an unknown address.
// Keep this DNS-only: Nginx and mail vhosts must bind to the local IP.
func publicDNSIPv4(listen, primary, public string) string {
	a, err := netip.ParseAddr(listen)
	if err != nil || !a.Is4() || !a.IsPrivate() || listen != primary {
		return listen
	}
	b, err := netip.ParseAddr(public)
	if err != nil || !b.Is4() || !b.IsGlobalUnicast() || b.IsPrivate() || b.IsLinkLocalUnicast() || netip.MustParsePrefix("100.64.0.0/10").Contains(b) {
		return listen
	}
	return b.String()
}
