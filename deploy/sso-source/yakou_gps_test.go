package api

import (
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"net/http/httptest"
	"testing"
	"yakoupanel.local/core/panel-api/internal/auth"
	"yakoupanel.local/core/panel-api/internal/ginctx"
)

func TestYakouGPSURLPolicy(t *testing.T) {
	for _, x := range []string{"https://gps.boxed.website", "https://webmail.example.com/"} {
		if safeSuiteURL(x) == "" {
			t.Fatalf("valid URL rejected: %s", x)
		}
	}
	for _, x := range []string{"http://gps.example.com", "javascript:alert(1)", "https://user@gps.example.com", "https://gps.example.com:444", "https://gps.example.com/?next=x", "https://gps.example.com/#x", "https://gps.example.com/other", "https://127.0.0.1", "//gps.example.com", "https://gps.example.com.evil.com@evil.com"} {
		if safeSuiteURL(x) != "" {
			t.Fatalf("invalid URL accepted: %s", x)
		}
	}
}

func TestYakouGPSGuardBeforeDB(t *testing.T) {
	for _, tc := range []struct {
		path, method string
		cl           *auth.AccessClaims
		demo         bool
	}{
		{"/admin/yakou-suite/gps", "GET", &auth.AccessClaims{}, false},
		{"/admin/yakou-suite/eligible", "GET", nil, false},
		{"/admin/yakou-suite/gps/01ARZ3NDEKTSV4RRFFQ69G5FAV/approve", "POST", &auth.AccessClaims{}, false},
		{"/admin/yakou-suite/gps/01ARZ3NDEKTSV4RRFFQ69G5FAV/reactivate", "POST", &auth.AccessClaims{}, false},
		{"/admin/yakou-suite/gps/01ARZ3NDEKTSV4RRFFQ69G5FAV/reactivate", "POST", &auth.AccessClaims{Source: auth.SourceKratos, ImpersonatedBy: "admin", IsAdmin: true}, false},
		{"/me/yakou-suite/gps", "GET", &auth.AccessClaims{ImpersonatedBy: "admin"}, false},
		{"/me/yakou-suite/gps", "POST", &auth.AccessClaims{}, true},
		{"/me/yakou-suite/sso", "POST", &auth.AccessClaims{Source: auth.SourceKratos, ImpersonatedBy: "admin"}, false},
		{"/me/yakou-suite/sso", "POST", &auth.AccessClaims{Source: auth.SourceKratos, IsAdmin: true}, false},
		{"/me/yakou-suite/sso", "POST", &auth.AccessClaims{}, true},
		{"/me/yakou-suite/links", "GET", &auth.AccessClaims{Source: auth.AuthSource(99)}, false},
	} {
		r := gin.New()
		r.Use(func(c *gin.Context) { ginctx.SetClaims(c, tc.cl); c.Next() })
		RegisterYakouGPSRoutes(r.Group(""), &gorm.DB{}, tc.demo)
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest(tc.method, tc.path, nil))
		if w.Code != 403 {
			t.Fatalf("%s got %d", tc.path, w.Code)
		}
	}
}

func TestYakouGPSEmailPolicy(t *testing.T) {
	for _, x := range []string{"client@example.com", "a+b@sub.example.ma"} {
		if !validGPSEmail(x) {
			t.Fatalf("valid email rejected: %q", x)
		}
	}
	for _, x := range []string{"", "client", "a@example", "a b@example.com", "a\n@example.com", "a@localhost"} {
		if validGPSEmail(x) {
			t.Fatalf("invalid email accepted: %q", x)
		}
	}
}

func TestYakouGPSPasswordPolicy(t *testing.T) {
	for _, p := range []string{"Fleet-Strong!123", "xX123456789!"} {
		if !validGPSPassword(p) {
			t.Fatal("valid password rejected")
		}
	}
	for _, p := range []string{"", "short", "with whitespace 123", "with\nnewline123", "كلمةمرور123456"} {
		if validGPSPassword(p) {
			t.Fatal("invalid password accepted")
		}
	}
}
