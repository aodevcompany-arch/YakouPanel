package reconciler

import (
	"testing"

	"yakoupanel.local/core/panel-api/internal/models"
)

func verifiedSubdomain(name string) models.Domain {
	return models.Domain{
		Name: name,
		OwnershipState: models.OwnershipState{
			OwnershipStatus: models.OwnershipVerified,
		},
	}
}

func subdomainDelegationSettings() *models.ServerSettings {
	return &models.ServerSettings{
		DNSEnabled: true,
		NS1Name:    "ns1.example.com",
		NS2Name:    "ns2.example.net",
	}
}

func TestDesiredSubdomainDelegationRecords_CreatesDirectVerifiedChildOnly(t *testing.T) {
	children := []models.Domain{
		verifiedSubdomain("blog.example.com"),
		verifiedSubdomain("shop.example.com"),
		verifiedSubdomain("deep.blog.example.com"),
		{
			Name: "pending.example.com",
			OwnershipState: models.OwnershipState{
				OwnershipStatus: models.OwnershipPending,
			},
		},
		{
			Name: "external.example.com",
			DNSDisabled: true,
			OwnershipState: models.OwnershipState{
				OwnershipStatus: models.OwnershipVerified,
			},
		},
		verifiedSubdomain("notexample.com"),
	}

	got := desiredSubdomainDelegationRecords("example.com", children, nil, subdomainDelegationSettings())
	if len(got) != 4 {
		t.Fatalf("expected 4 NS records for two direct verified children and two nameservers; got %d: %#v", len(got), got)
	}
	want := map[string]bool{
		"blog|ns1.example.com": true,
		"blog|ns2.example.net": true,
		"shop|ns1.example.com": true,
		"shop|ns2.example.net": true,
	}
	for _, rec := range got {
		key := rec.Name + "|" + rec.Content
		if !want[key] {
			t.Errorf("unexpected delegation record: %s %s %s", rec.Name, rec.Type, rec.Content)
		}
		if rec.Type != "NS" || !rec.Managed || managedBy(rec) != subdomainDelegationManagedBy || !rec.IsEnabled {
			t.Errorf("delegation record must be managed and enabled: %#v", rec)
		}
		delete(want, key)
	}
	if len(want) != 0 {
		t.Errorf("missing delegation records: %#v", want)
	}
}

func TestDesiredSubdomainDelegationRecords_RespectsManualRecords(t *testing.T) {
	children := []models.Domain{
		verifiedSubdomain("manual-ns.example.com"),
		verifiedSubdomain("manual-a.example.com"),
		verifiedSubdomain("manual-cname.example.com"),
		verifiedSubdomain("ds-kept.example.com"),
	}
	existing := []models.DNSRecord{
		{Name: "manual-ns", Type: "NS", Content: "customer-ns.example.net", IsEnabled: true},
		{Name: "manual-a", Type: "A", Content: "192.0.2.10", IsEnabled: true},
		{Name: "manual-cname", Type: "CNAME", Content: "target.example.net", IsEnabled: true},
		{Name: "ds-kept", Type: "DS", Content: "12345 13 2 ABCDEF", IsEnabled: true},
	}

	got := desiredSubdomainDelegationRecords("example.com", children, existing, subdomainDelegationSettings())
	if len(got) != 2 {
		t.Fatalf("only the DS-compatible child should receive NS1+NS2; got %d: %#v", len(got), got)
	}
	for _, rec := range got {
		if rec.Name != "ds-kept" || rec.Type != "NS" {
			t.Errorf("manual DNS record was overridden: %#v", rec)
		}
	}
}

func TestDesiredSubdomainDelegationRecords_IgnoresDisabledManualRecords(t *testing.T) {
	children := []models.Domain{verifiedSubdomain("blog.example.com")}
	existing := []models.DNSRecord{
		{Name: "blog", Type: "A", Content: "192.0.2.10", IsEnabled: false},
	}
	got := desiredSubdomainDelegationRecords("example.com", children, existing, subdomainDelegationSettings())
	if len(got) != 2 {
		t.Fatalf("disabled manual record must not block delegation; got %d", len(got))
	}
}

func TestDesiredSubdomainDelegationRecords_RejectsInvalidNameservers(t *testing.T) {
	children := []models.Domain{verifiedSubdomain("blog.example.com")}
	srv := &models.ServerSettings{DNSEnabled: true, NS1Name: "ns1.example.com;DROP", NS2Name: "127.0.0.1"}
	got := desiredSubdomainDelegationRecords("example.com", children, nil, srv)
	if len(got) != 0 {
		t.Fatalf("invalid nameserver targets must never be emitted: %#v", got)
	}
}

func TestIsDirectSubdomainName(t *testing.T) {
	cases := []struct {
		child, parent string
		want          bool
	}{
		{"blog.example.com", "example.com", true},
		{"deep.blog.example.com", "example.com", false},
		{"example.com", "example.com", false},
		{"notexample.com", "example.com", false},
		{"blog.example.com.", "example.com.", true},
	}
	for _, tc := range cases {
		t.Run(tc.child+"__"+tc.parent, func(t *testing.T) {
			if got := isDirectSubdomainName(tc.child, tc.parent); got != tc.want {
				t.Errorf("isDirectSubdomainName(%q, %q) = %v, want %v", tc.child, tc.parent, got, tc.want)
			}
		})
	}
}

func TestNormalizeDNSHost(t *testing.T) {
	for _, good := range []string{"ns1.example.com", "ns-2.example.net", "ns1.example.co.uk"} {
		if _, ok := normalizeDNSHost(good); !ok {
			t.Errorf("expected valid nameserver hostname %q", good)
		}
	}
	for _, bad := range []string{"", "localhost", "127.0.0.1", "ns1.example.com;id", "ns1..example.com", "-ns.example.com", "ns-.example.com", "ns1.example.com:53"} {
		if _, ok := normalizeDNSHost(bad); ok {
			t.Errorf("expected invalid nameserver hostname %q", bad)
		}
	}
}

func TestSubdomainDelegationAllowedRequiresParentConsentAcrossTenants(t *testing.T) {
	parent := &models.Domain{UserID: "owner-a"}
	child := &models.Domain{UserID: "owner-a"}
	if !subdomainDelegationAllowed(parent, child) {
		t.Fatal("same-owner subdomain must be delegated without cross-tenant consent")
	}

	child.UserID = "owner-b"
	if subdomainDelegationAllowed(parent, child) {
		t.Fatal("cross-tenant child must not be delegated when parent consent is disabled")
	}

	parent.AllowSubdomainDelegation = true
	if !subdomainDelegationAllowed(parent, child) {
		t.Fatal("cross-tenant child should be delegated after parent owner opts in")
	}

	if subdomainDelegationAllowed(nil, child) || subdomainDelegationAllowed(parent, nil) {
		t.Fatal("nil domains must fail closed")
	}
}
