package api

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
)

// The random nonce cannot be redeemed with another browser's session cookie.
// Retains the existing 43-byte token schema and atomic single-use semantics.
func yakouTerminalBoundToken(cookie, nonce string) string {
	mac := hmac.New(sha256.New, []byte(cookie))
	mac.Write([]byte("yakou-root-terminal-v1\x00"))
	mac.Write([]byte(nonce))
	return base64.RawURLEncoding.EncodeToString(mac.Sum(nil))
}

func yakouTerminalIdentityAllowed(wantID, gotID, wantIP, gotIP, aal string) bool {
	return wantID != "" && wantID == gotID && wantIP != "" && gotIP != "" && (wantIP == gotIP || aal == "aal2")
}
