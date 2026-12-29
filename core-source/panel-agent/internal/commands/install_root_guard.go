package commands

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// assertSafeInstallRoot rejects a symlinked or non-directory install target
// before the installer runs privileged filesystem operations. Missing target
// components are allowed because a new subdirectory may be created later.
func assertSafeInstallRoot(root string) error {
	if root == "" || !filepath.IsAbs(root) || filepath.Clean(root) != root || root == string(os.PathSeparator) {
		return fmt.Errorf("install root must be an absolute, clean, non-root path")
	}

	rel := strings.TrimPrefix(root, string(os.PathSeparator))
	current := string(os.PathSeparator)
	parts := strings.Split(rel, string(os.PathSeparator))
	for index, part := range parts {
		if part == "" || part == "." || part == ".." {
			return fmt.Errorf("install root contains an unsafe path component")
		}
		current = filepath.Join(current, part)
		info, err := os.Lstat(current)
		if os.IsNotExist(err) {
			return nil
		}
		if err != nil {
			return fmt.Errorf("inspect install root %s: %w", current, err)
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return fmt.Errorf("install root contains a symbolic link: %s", current)
		}
		if !info.IsDir() {
			return fmt.Errorf("install root component is not a directory: %s", current)
		}
		if index == len(parts)-1 {
			return nil
		}
	}
	return nil
}
