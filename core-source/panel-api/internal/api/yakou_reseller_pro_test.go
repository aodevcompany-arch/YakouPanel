package api

import (
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"net/http/httptest"
	"testing"
	"yakoupanel.local/core/panel-api/internal/auth"
	"yakoupanel.local/core/panel-api/internal/ginctx"
)

func TestYakouResellerProActionValidation(t *testing.T) {
	p := "01ARZ3NDEKTSV4RRFFQ69G5FAV"
	bad := "root"
	other := "01ARZ3NDEKTSV4RRFFQ69G5FAW"
	for _, tc := range []struct {
		action string
		pkg    *string
		want   bool
	}{{"suspend", nil, true}, {"unsuspend", nil, true}, {"suspend", &p, false}, {"change_package", &p, true}, {"change_package", nil, false}, {"change_package", &bad, false}, {"delete", nil, false}, {"reset_password", nil, false}} {
		if validResellerAction(tc.action, tc.pkg) != tc.want {
			t.Fatalf("unexpected validation for %s", tc.action)
		}
	}
	if !resellerActionSatisfied("suspend", nil, resellerActionClient{Suspended: true}) || resellerActionSatisfied("unsuspend", nil, resellerActionClient{Suspended: true}) || !resellerActionSatisfied("change_package", &p, resellerActionClient{PackageID: &p}) || resellerActionSatisfied("change_package", &p, resellerActionClient{PackageID: &other}) || resellerActionSatisfied("change_package", &p, resellerActionClient{}) {
		t.Fatal("completion state mismatch")
	}
}
func TestYakouResellerProRoutesDenyBeforeDB(t *testing.T) {
	for _, tc := range []struct {
		path, method string
		cl           *auth.AccessClaims
		demo         bool
	}{
		{"/admin/yakou-resellers/pro/plans", "GET", &auth.AccessClaims{}, false},
		{"/admin/yakou-resellers/01ARZ3NDEKTSV4RRFFQ69G5FAV/policy", "PUT", &auth.AccessClaims{}, false},
		{"/admin/yakou-resellers/pro/actions/1/resolve", "POST", &auth.AccessClaims{}, false},
		{"/admin/yakou-resellers/pro/actions/1/resolve", "POST", &auth.AccessClaims{IsAdmin: true}, true},
		{"/me/yakou-reseller/pro/actions", "POST", &auth.AccessClaims{ImpersonatedBy: "admin"}, false},
		{"/me/yakou-reseller/pro/actions", "POST", &auth.AccessClaims{}, true},
		{"/me/yakou-reseller/pro/actions/1/cancel", "POST", &auth.AccessClaims{Source: auth.AuthSource(99)}, false},
	} {
		r := gin.New()
		r.Use(func(c *gin.Context) { ginctx.SetClaims(c, tc.cl); c.Next() })
		RegisterYakouResellerRoutes(r.Group(""), &gorm.DB{}, tc.demo)
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest(tc.method, tc.path, nil))
		if w.Code != 403 {
			t.Fatalf("%s got %d", tc.path, w.Code)
		}
	}
}
