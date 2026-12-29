package dbreserve

import "testing"

func TestDatabase(t *testing.T) {
	for name, want := range map[string]bool{
		"mysql": true, "MySQL": true, "sys": true, "crowdsec": true, "yakoupanel": true,
		"yakoupanel_panel": true, "YAKOUPANEL_kratos": true, "template1": true,
		"alice_wp": false, "yakoupaneldemo_wp": false, "sysadmin_db": false, "": false,
	} {
		if got := Database(name); got != want {
			t.Errorf("Database(%q) = %v, want %v", name, got, want)
		}
	}
}

func TestUser(t *testing.T) {
	for name, want := range map[string]bool{
		"root": true, "ROOT": true, "mariadb.sys": true, "yakoupanel": true, "yakoupanel_pdns": true,
		"yakoupanel-stalwart-ro": true, "jb_s_alice_wp": true, "debian-sys-maint": true,
		"alice_u": false, "rootkit_db": false, "yakoupaneldemo_wp": false, "jb_alice": false, "": false,
	} {
		if got := User(name); got != want {
			t.Errorf("User(%q) = %v, want %v", name, got, want)
		}
	}
}
