// Command yakoupanel is the entry point for the YakouPanel Panel. It serves
// both the HTTP(S) API (`yakoupanel serve`) and administrative CLI commands
// (`yakoupanel user list`, `yakoupanel system info`, `yakoupanel migrate up`, …).
//
// Running `yakoupanel` with no subcommand prints help. The previous bare
// `main()` that started the server directly is now behind `yakoupanel serve`.
package main

import (
	"fmt"
	"os"
)

const defaultConfigPath = "/etc/yakoupanel/config.toml"

func main() {
	if err := newRootCmd().Execute(); err != nil {
		fmt.Fprintln(os.Stderr, "Error:", err)
		os.Exit(1)
	}
}
