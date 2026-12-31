package api

import (
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"net/http/httptest"
	"testing"
	"yakoupanel.local/core/panel-api/internal/auth"
	"yakoupanel.local/core/panel-api/internal/ginctx"
)

func TestYakouResellerSession(t *testing.T) {
	for _, c := range []struct {
		cl          *auth.AccessClaims
		admin, want bool
	}{
		{nil, false, false}, {&auth.AccessClaims{}, false, true}, {&auth.AccessClaims{}, true, false}, {&auth.AccessClaims{IsAdmin: true}, true, true}, {&auth.AccessClaims{ImpersonatedBy: "admin"}, false, false}, {&auth.AccessClaims{Source: auth.AuthSource(99)}, false, false},
	} {
		if resellerSessionAllowed(c.cl, c.admin) != c.want {
			t.Fatal("session guard mismatch")
		}
	}
}
func TestYakouResellerInput(t *testing.T) {
	if !resellerInput("a@example.com", "example.com") {
		t.Fatal("valid input rejected")
	}
	for _, d := range []string{"localhost", "-a.com", "a..com", "https://a.com", "a.com/path"} {
		if resellerInput("a@example.com", d) {
			t.Fatal(d)
		}
	}
	if resellerInput("Name <a@example.com>", "example.com") {
		t.Fatal("display name accepted")
	}
}

func TestYakouResellerCapacity(t *testing.T) {
	for _, c := range []struct {
		limit            int
		clients, pending int64
		converting, want bool
	}{
		{5, 4, 1, false, false}, {5, 4, 1, true, true}, {5, 5, 0, true, false}, {5, 3, 1, false, true}, {1, 0, 0, false, true},
	} {
		if resellerHasSlot(c.limit, c.clients, c.pending, c.converting) != c.want {
			t.Fatalf("capacity mismatch: %+v", c)
		}
	}
}
func TestYakouResellerIdentifiers(t *testing.T) {
	if !resellerID("01ARZ3NDEKTSV4RRFFQ69G5FAV") || resellerID("81ARZ3NDEKTSV4RRFFQ69G5FAV") || resellerID("invalid") {
		t.Fatal("invalid ULID handling")
	}
	for _, s := range []string{"0", "-1", "1abc", "18446744073709551616"} {
		if resellerRequestID(s) {
			t.Fatal(s)
		}
	}
	if !resellerRequestID("1") {
		t.Fatal("valid request ID refused")
	}
}
func TestYakouResellerRoutesGuardBeforeDB(t *testing.T) {
	// An intentionally uninitialised DB would panic if a denied caller reached SQL.
	for _, v := range []struct {
		path, method string
		cl           *auth.AccessClaims
		demo         bool
	}{
		{"/admin/yakou-resellers/accounts?kind=client", "GET", &auth.AccessClaims{}, false},
		{"/admin/yakou-resellers/accounts?kind=reseller", "GET", nil, false},
		{"/me/yakou-reseller/requests/1/cancel", "POST", &auth.AccessClaims{ImpersonatedBy: "admin"}, false},
		{"/me/yakou-reseller/requests/1/cancel", "POST", &auth.AccessClaims{}, true},
		{"/admin/yakou-resellers/requests/1/reject", "POST", &auth.AccessClaims{IsAdmin: true}, true},
	} {
		r := gin.New()
		r.Use(func(c *gin.Context) { ginctx.SetClaims(c, v.cl); c.Next() })
		RegisterYakouResellerRoutes(r.Group(""), &gorm.DB{}, v.demo)
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest(v.method, v.path, nil))
		if w.Code != 403 {
			t.Fatalf("%s: got %d", v.path, w.Code)
		}
	}
}
