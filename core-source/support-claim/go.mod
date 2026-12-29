// support-claim: standalone operator-run claim/redeem service for YakouPanel
// diagnostic bundles. Stdlib-only; its own module so it builds + deploys
// independently of the panel (the root go.mod's `go build ./...` ignores it).
module yakoupanel.local/core/support-claim

go 1.24
