package api

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"time"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"net"
	"net/url"
	"os"
	"regexp"
	"strings"

	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"yakoupanel.local/core/panel-api/internal/ginctx"
)

type suiteLinks struct {
	GPS              string `json:"gps"`
	Webmail          string `json:"webmail"`
	Fleet            string `json:"fleet,omitempty"`
	SelfServiceLimit int    `json:"self_service_limit"`
	PasswordSetup    bool   `json:"password_setup"`
}

func safeSuiteURL(s string) string {
	u, e := url.Parse(s)
	if e != nil || u.Scheme != "https" || u.User != nil || u.Port() != "" || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") || net.ParseIP(u.Hostname()) != nil || !resellerDomain.MatchString(u.Hostname()) || u.Host != u.Hostname() {
		return ""
	}
	return "https://" + u.Hostname() + "/"
}
func loadSuiteLinks() suiteLinks {
	var l suiteLinks
	b, e := os.ReadFile("/etc/yakoupanel-panel/yakou-suite-links.json")
	if os.IsNotExist(e) {
		b, e = os.ReadFile("/etc/yakou-suite-links.json")
	}
	if e != nil || len(b) > 8192 || json.Unmarshal(b, &l) != nil {
		return suiteLinks{}
	}
	l.GPS = safeSuiteURL(l.GPS)
	l.Webmail = safeSuiteURL(l.Webmail)
	if l.GPS == "" || l.Fleet != l.GPS+"fleet/" {
		l.Fleet = ""
	}
	if l.SelfServiceLimit < 1 || l.SelfServiceLimit > 500 {
		l.SelfServiceLimit = 0
	}
	// The root-only private key never enters the panel process.
	l.PasswordSetup = gpsPublicKey() != nil
	if !l.PasswordSetup {
		l.SelfServiceLimit = 0
	}
	return l
}

func gpsPublicKey() *rsa.PublicKey {
	b, err := os.ReadFile("/etc/yakoupanel-panel/yakou-gps-password-public.pem")
	if err != nil || len(b) > 8192 {
		return nil
	}
	block, _ := pem.Decode(b)
	if block == nil || block.Type != "PUBLIC KEY" {
		return nil
	}
	parsed, err := x509.ParsePKIXPublicKey(block.Bytes)
	if err != nil {
		return nil
	}
	key, ok := parsed.(*rsa.PublicKey)
	if !ok || key.N.BitLen() != 2048 {
		return nil
	}
	return key
}
func validGPSPassword(p string) bool {
	if len(p) < 12 || len(p) > 64 {
		return false
	}
	for _, c := range []byte(p) {
		if c < 33 || c > 126 {
			return false
		}
	}
	return true
}

var gpsEmailPattern = regexp.MustCompile("^[A-Za-z0-9.!#$%&*+/=?^_`{|}~\\-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$")

func validGPSEmail(s string) bool { return len(s) <= 255 && gpsEmailPattern.MatchString(s) }

type gpsAccount struct {
	Username    string `json:"username,omitempty"`
	UserID      string `json:"user_id"`
	Email       string `json:"email"`
	Status      string `json:"status"`
	DeviceLimit int    `json:"device_limit"`
}

const gpsSSOOrigin = "https://gps.boxed.website/"
const gpsSSOIssueSocket = "/run/yakou-gps-sso/issue.sock"

var gpsSSOCode = regexp.MustCompile("^[A-Za-z0-9_-]{43}$")

// The privileged broker issues only a short-lived one-time opaque code. It
// checks the current mapping independently; no Traccar credential ever enters
// the panel process or JavaScript response.
func issueGPSCode(ctx context.Context, uid string) (string, error) {
	transport := &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{Timeout: 3 * time.Second}).DialContext(ctx, "unix", gpsSSOIssueSocket)
	}, DisableKeepAlives: true}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: 12 * time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}
	body, _ := json.Marshal(map[string]string{"user_id": uid})
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://localhost/issue", bytes.NewReader(body))
	if err != nil { return "", err }
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil { return "", err }
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK { return "", errResellerDenied }
	var result struct { Code string `json:"code"` }
	if json.NewDecoder(io.LimitReader(resp.Body, 2048)).Decode(&result) != nil || !gpsSSOCode.MatchString(result.Code) {
		return "", errResellerDenied
	}
	return result.Code, nil
}

func RegisterYakouGPSRoutes(g *gin.RouterGroup, db *gorm.DB, demo bool) {
	if db == nil {
		return
	}
	m := g.Group("/me/yakou-suite", resellerGuard(db, false, demo))
	m.GET("/links", func(c *gin.Context) { c.JSON(200, loadSuiteLinks()) })
	m.POST("/sso", func(c *gin.Context) {
		c.Header("Cache-Control", "no-store")
		c.Header("Referrer-Policy", "no-referrer")
		id := ginctx.Claims(c).UserID
		if !resellerID(id) || loadSuiteLinks().GPS != gpsSSOOrigin {
			c.JSON(409, gin.H{"error": "gps_sso_unavailable"})
			return
		}
		var count int64
		if err := db.WithContext(c.Request.Context()).Table("yakou_gps_accounts AS g").
			Joins("JOIN users u ON u.id=g.user_id").
			Where("g.user_id=? AND g.status='active' AND g.gps_id IS NOT NULL AND g.device_limit BETWEEN 1 AND 500 AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email", id).Count(&count).Error; err != nil || count != 1 {
			c.JSON(403, gin.H{"error": "gps_access_not_active"})
			return
		}
		code, err := issueGPSCode(c.Request.Context(), id)
		if err != nil {
			c.JSON(503, gin.H{"error": "gps_sso_unavailable"})
			return
		}
		c.JSON(200, gin.H{"code": code, "destination": gpsSSOOrigin + "yakou/sso/start"})
	})

	m.GET("/gps", func(c *gin.Context) {
		var row gpsAccount
		if e := db.WithContext(c.Request.Context()).Table("yakou_gps_accounts").Where("user_id=?", ginctx.Claims(c).UserID).Scan(&row).Error; e != nil {
			c.JSON(500, gin.H{"error": "internal"})
			return
		}
		c.JSON(200, gin.H{"account": row, "links": loadSuiteLinks()})
	})
	m.POST("/gps", func(c *gin.Context) {
		links := loadSuiteLinks()
		if links.GPS == "" {
			c.JSON(409, gin.H{"error": "gps_not_configured"})
			return
		}
		id := ginctx.Claims(c).UserID
		var in struct {
			Password string `json:"password"`
		}
		if c.ShouldBindJSON(&in) != nil {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		var cipher []byte
		if in.Password != "" {
			key := gpsPublicKey()
			if key == nil || !validGPSPassword(in.Password) {
				c.JSON(400, gin.H{"error": "invalid_gps_password"})
				return
			}
			var err error
			cipher, err = rsa.EncryptOAEP(sha256.New(), rand.Reader, key, []byte(in.Password), []byte("yakou-gps:"+id))
			if err != nil {
				c.JSON(500, gin.H{"error": "internal"})
				return
			}
		} else if links.PasswordSetup {
			c.JSON(400, gin.H{"error": "gps_password_required"})
			return
		}
		// Derive identity from the authenticated hosting account, never request input.
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			var owner gpsAccount
			if e := tx.Raw("SELECT id AS user_id,email FROM users WHERE id=? AND is_admin=0 AND suspended=0 AND username IS NOT NULL AND linux_uid IS NOT NULL FOR UPDATE", id).Scan(&owner).Error; e != nil {
				return e
			}
			if owner.UserID == "" || !validGPSEmail(owner.Email) {
				return errResellerDenied
			}
			if len(cipher) == 0 {
				return tx.Exec("INSERT IGNORE INTO yakou_gps_accounts(user_id,email) VALUES (?,?)", id, owner.Email).Error
			}
			if err := tx.Exec("INSERT IGNORE INTO yakou_gps_accounts(user_id,email) VALUES (?,?)", id, owner.Email).Error; err != nil {
				return err
			}
			status, limit := "pending", 5
			if links.SelfServiceLimit > 0 {
				status, limit = "queued", links.SelfServiceLimit
			}
			result := tx.Exec("UPDATE yakou_gps_accounts SET email=?,password_cipher=?,status=?,device_limit=? WHERE user_id=? AND status='pending' AND gps_id IS NULL", owner.Email, cipher, status, limit, id)
			if result.Error != nil {
				return result.Error
			}
			if result.RowsAffected != 1 {
				return errResellerDenied
			}
			return nil
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"ok": true})
	})
	a := g.Group("/admin/yakou-suite", resellerGuard(db, true, demo))
	a.GET("/links", func(c *gin.Context) { c.JSON(200, loadSuiteLinks()) })
	a.GET("/gps", func(c *gin.Context) {
		rows := make([]gpsAccount, 0)
		if e := db.WithContext(c.Request.Context()).Table("yakou_gps_accounts AS g").Select("g.user_id,g.email,g.status,g.device_limit,COALESCE(u.username,'') AS username").Joins("LEFT JOIN users u ON u.id=g.user_id").Order("g.updated_at DESC").Limit(500).Scan(&rows).Error; e != nil {
			c.JSON(500, gin.H{"error": "internal"})
			return
		}
		c.JSON(200, gin.H{"accounts": rows, "links": loadSuiteLinks()})
	})
	a.GET("/eligible", func(c *gin.Context) {
		q := strings.TrimSpace(c.Query("q"))
		if len(q) > 255 {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		rows := make([]gpsAccount, 0)
		e := db.WithContext(c.Request.Context()).Table("users AS u").Select("u.id AS user_id,u.email,u.username").Where("u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND NOT EXISTS (SELECT 1 FROM yakou_gps_accounts g WHERE g.user_id=u.id)").Where("LOCATE(?,u.email)>0 OR LOCATE(?,u.username)>0 OR u.id=?", q, q, q).Order("u.email").Limit(50).Scan(&rows).Error
		if e != nil {
			c.JSON(500, gin.H{"error": "internal"})
			return
		}
		c.JSON(200, gin.H{"accounts": rows})
	})
	a.POST("/gps/:id/approve", func(c *gin.Context) {
		id := c.Param("id")
		var in struct {
			DeviceLimit int `json:"device_limit"`
		}
		if !resellerID(id) || c.ShouldBindJSON(&in) != nil || in.DeviceLimit < 1 || in.DeviceLimit > 500 || loadSuiteLinks().GPS == "" {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			var owner gpsAccount
			if e := tx.Raw("SELECT id AS user_id,email FROM users WHERE id=? AND is_admin=0 AND suspended=0 AND username IS NOT NULL AND linux_uid IS NOT NULL FOR UPDATE", id).Scan(&owner).Error; e != nil {
				return e
			}
			if owner.UserID == "" || !validGPSEmail(owner.Email) {
				return errResellerDenied
			}
			if e := tx.Exec("INSERT IGNORE INTO yakou_gps_accounts(user_id,email) VALUES (?,?)", id, owner.Email).Error; e != nil {
				return e
			}
			r := tx.Exec("UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id SET g.email=u.email,g.status='queued',g.device_limit=? WHERE g.user_id=? AND g.status='pending' AND g.gps_id IS NULL AND BINARY u.email=BINARY ? AND u.is_admin=0 AND u.suspended=0 AND u.linux_uid IS NOT NULL", in.DeviceLimit, id, owner.Email)
			if r.Error != nil {
				return r.Error
			}
			if r.RowsAffected != 1 {
				return errResellerDenied
			}
			return nil
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"ok": true})
	})
	// Reactivate the existing, revoked mapping. The root worker verifies the
	// current Traccar identity and policy before it enables that same account.
	a.POST("/gps/:id/reactivate", func(c *gin.Context) {
		id := c.Param("id")
		if !resellerID(id) || loadSuiteLinks().GPS == "" {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		r := db.WithContext(c.Request.Context()).Exec(`
			UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id
			SET g.status='reactivating'
			WHERE g.user_id=? AND g.status='revoked' AND g.gps_id IS NOT NULL
			AND g.device_limit BETWEEN 1 AND 500 AND u.is_admin=0 AND u.suspended=0
			AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL
			AND BINARY u.email=BINARY g.email`, id)
		if r.Error != nil {
			c.JSON(500, gin.H{"error": "internal"})
			return
		}
		if r.RowsAffected != 1 {
			c.JSON(409, gin.H{"error": "gps_conflict"})
			return
		}
		c.JSON(200, gin.H{"ok": true})
	})
	a.POST("/gps/:id/revoke", func(c *gin.Context) {
		id := c.Param("id")
		if !resellerID(id) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		r := db.WithContext(c.Request.Context()).Exec("UPDATE yakou_gps_accounts SET status='revoking' WHERE user_id=? AND status='active' AND gps_id IS NOT NULL", id)
		if r.Error != nil {
			c.JSON(500, gin.H{"error": "internal"})
			return
		}
		if r.RowsAffected != 1 {
			c.JSON(409, gin.H{"error": "gps_conflict"})
			return
		}
		c.JSON(200, gin.H{"ok": true})
	})

}
