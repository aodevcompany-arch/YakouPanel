package api

import (
	"errors"
	"net/http"
	"net/mail"
	"regexp"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"
	"gorm.io/gorm"
	"yakoupanel.local/core/panel-api/internal/auth"
	"yakoupanel.local/core/panel-api/internal/ginctx"
	"yakoupanel.local/core/panel-api/internal/models"
)

// Resellers are never admins. New accounts are provisioned by an operator via
// the existing user workflow, then assigned. No cross-tenant impersonation.
// All mutations use the existing authenticated, CSRF and audit middleware.
var errResellerDenied = errors.New("reseller action denied")
var resellerIDPattern = regexp.MustCompile(`^[0-7][0-9A-HJKMNP-TV-Z]{25}$`)
var resellerDomain = regexp.MustCompile(`^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)

type yakouReseller struct {
	UserID             string  `json:"user_id"`
	Username           *string `json:"username,omitempty"`
	Email              string  `json:"email,omitempty"`
	MaxClients         int     `json:"max_clients"`
	Enabled            bool    `json:"enabled"`
	PackagesRestricted bool    `json:"packages_restricted"`
}
type yakouResellerClient struct {
	ID         string  `json:"id"`
	ResellerID string  `json:"reseller_id"`
	Username   *string `json:"username"`
	Email      string  `json:"email"`
	Suspended  bool    `json:"suspended"`
	PackageID  *string `json:"package_id"`
}
type yakouResellerRequest struct {
	ID         uint64  `json:"id"`
	ResellerID string  `json:"reseller_id"`
	Email      string  `json:"email"`
	Domain     string  `json:"domain"`
	Status     string  `json:"status"`
	PackageID  *string `json:"package_id"`
}

func resellerSessionAllowed(cl *auth.AccessClaims, admin bool) bool {
	return cl != nil && cl.Source == auth.SourceKratos && cl.ImpersonatedBy == "" && cl.IsAdmin == admin
}
func resellerGuard(db *gorm.DB, admin bool, demo bool) gin.HandlerFunc {
	return func(c *gin.Context) {
		cl := ginctx.Claims(c)
		if !resellerSessionAllowed(cl, admin) {
			c.AbortWithStatusJSON(403, gin.H{"error": "forbidden"})
			return
		}
		if demo && c.Request.Method != http.MethodGet {
			c.AbortWithStatusJSON(403, gin.H{"error": "demo_mode"})
			return
		}
		var u models.User
		if err := db.WithContext(c.Request.Context()).Select("id", "is_admin", "suspended").First(&u, "id = ?", cl.UserID).Error; err != nil || u.Suspended || u.IsAdmin != admin {
			c.AbortWithStatusJSON(403, gin.H{"error": "forbidden"})
			return
		}
		c.Next()
	}
}
func resellerFailure(c *gin.Context, err error) {
	if errors.Is(err, errResellerDenied) || errors.Is(err, gorm.ErrRecordNotFound) {
		c.JSON(409, gin.H{"error": "reseller_conflict"})
		return
	}
	c.JSON(500, gin.H{"error": "internal"})
}
func resellerID(s string) bool {
	return resellerIDPattern.MatchString(s)
}

// A valid approval converts one existing reservation into a client slot.
// The caller still verifies the request owner, status and email under lock.
func resellerHasSlot(limit int, clients, pending int64, converting bool) bool {
	if converting && pending > 0 {
		pending--
	}
	return clients+pending < int64(limit)
}
func resellerRequestID(s string) bool { n, e := strconv.ParseUint(s, 10, 64); return e == nil && n > 0 }
func resellerInput(email, domain string) bool {
	a, e := mail.ParseAddress(email)
	return e == nil && a.Address == email && len(email) <= 255 && len(domain) <= 253 && resellerDomain.MatchString(domain)
}
func lockReseller(tx *gorm.DB, id string) (yakouReseller, error) {
	var r yakouReseller
	e := tx.Raw("SELECT r.user_id,r.max_clients,r.enabled,r.packages_restricted FROM yakou_resellers r JOIN users u ON u.id=r.user_id WHERE r.user_id=? AND u.is_admin=0 AND u.suspended=0 FOR UPDATE", id).Scan(&r).Error
	if e != nil {
		return r, e
	}
	if r.UserID == "" || !r.Enabled {
		return r, errResellerDenied
	}
	return r, nil
}

func RegisterYakouResellerRoutes(g *gin.RouterGroup, db *gorm.DB, demo bool) {
	if db == nil {
		return
	}
	a := g.Group("/admin/yakou-resellers", resellerGuard(db, true, demo))
	// Only administrators may enumerate eligible hosting accounts. No password,
	// token, or system-account details are returned by this directory.
	a.GET("/accounts", func(c *gin.Context) {
		search := strings.TrimSpace(c.Query("q"))
		if len(search) > 255 {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		q := db.WithContext(c.Request.Context()).Table("users AS u").
			Select("u.id,u.username,u.email,u.suspended,u.package_id").
			Where("u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL").
			Where("NOT EXISTS (SELECT 1 FROM yakou_reseller_clients m WHERE m.client_id=u.id)")
		switch c.Query("kind") {
		case "reseller": // Existing resellers are eligible for editing.
		case "client":
			q = q.Where("NOT EXISTS (SELECT 1 FROM yakou_resellers r WHERE r.user_id=u.id)")
		default:
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		if search != "" {
			q = q.Where("LOCATE(?,u.username)>0 OR LOCATE(?,u.email)>0 OR u.id=?", search, search, search)
		}
		rows := make([]yakouResellerClient, 0)
		if e := q.Order("u.username,u.id").Limit(50).Scan(&rows).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"accounts": rows})
	})
	a.GET("", func(c *gin.Context) {
		q := db.WithContext(c.Request.Context())
		rs := make([]yakouReseller, 0)
		clients := make([]yakouResellerClient, 0)
		requests := make([]yakouResellerRequest, 0)
		if e := q.Table("yakou_resellers AS r").Select("r.user_id,r.max_clients,r.enabled,r.packages_restricted,u.username,u.email").Joins("JOIN users u ON u.id=r.user_id").Order("r.user_id").Limit(500).Find(&rs).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if e := q.Raw("SELECT u.id, m.reseller_id, u.username,u.email,u.suspended,u.package_id FROM yakou_reseller_clients m JOIN users u ON u.id=m.client_id WHERE u.is_admin=0 ORDER BY u.id LIMIT 2000").Scan(&clients).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if e := q.Table("yakou_reseller_requests").Order("CASE WHEN status='pending' THEN 0 ELSE 1 END, id DESC").Limit(500).Find(&requests).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		var total, assigned, pending int64
		if e := q.Table("yakou_resellers").Count(&total).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if e := q.Table("yakou_reseller_clients").Count(&assigned).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if e := q.Table("yakou_reseller_requests").Where("status=?", "pending").Count(&pending).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"resellers": rs, "clients": clients, "requests": requests, "stats": gin.H{"resellers": total, "clients": assigned, "pending": pending}})
	})
	a.PUT("/:id", func(c *gin.Context) {
		id := c.Param("id")
		var in struct {
			MaxClients int   `json:"max_clients"`
			Enabled    *bool `json:"enabled"`
		}
		if !resellerID(id) || c.ShouldBindJSON(&in) != nil || in.Enabled == nil || in.MaxClients < 1 || in.MaxClients > 500 {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			var u models.User
			if e := tx.Raw("SELECT id,is_admin,suspended,username FROM users WHERE id=? FOR UPDATE", id).Scan(&u).Error; e != nil {
				return e
			}
			if u.ID == "" || u.IsAdmin || u.Suspended || u.Username == nil {
				return errResellerDenied
			}
			var n int64
			if e := tx.Table("yakou_reseller_clients").Where("client_id=?", id).Count(&n).Error; e != nil {
				return e
			}
			if n > 0 {
				return errResellerDenied
			}
			if e := tx.Table("yakou_reseller_clients").Where("reseller_id=?", id).Count(&n).Error; e != nil {
				return e
			}
			var pending int64
			if e := tx.Table("yakou_reseller_requests").Where("reseller_id=? AND status='pending'", id).Count(&pending).Error; e != nil {
				return e
			}
			if n+pending > int64(in.MaxClients) {
				return errResellerDenied
			}
			return tx.Exec("INSERT INTO yakou_resellers(user_id,max_clients,enabled) VALUES(?,?,?) ON DUPLICATE KEY UPDATE max_clients=VALUES(max_clients),enabled=VALUES(enabled)", id, in.MaxClients, *in.Enabled).Error
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
	a.POST("/:id/clients", func(c *gin.Context) {
		id := c.Param("id")
		var in struct {
			ClientID  string `json:"client_id"`
			RequestID uint64 `json:"request_id"`
		}
		if !resellerID(id) || c.ShouldBindJSON(&in) != nil || !resellerID(in.ClientID) || id == in.ClientID {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			var u models.User
			if e := tx.Raw("SELECT id,is_admin,suspended,email,username,package_id FROM users WHERE id=? FOR UPDATE", in.ClientID).Scan(&u).Error; e != nil {
				return e
			}
			if u.ID == "" || u.IsAdmin || u.Suspended || u.Username == nil {
				return errResellerDenied
			}
			var n int64
			if e := tx.Table("yakou_resellers").Where("user_id=?", in.ClientID).Count(&n).Error; e != nil {
				return e
			}
			if n > 0 {
				return errResellerDenied
			}
			r, e := lockReseller(tx, id)
			if e != nil {
				return e
			}
			if e = tx.Table("yakou_reseller_clients").Where("reseller_id=?", id).Count(&n).Error; e != nil {
				return e
			}
			var pending int64
			if e = tx.Table("yakou_reseller_requests").Where("reseller_id=? AND status='pending'", id).Count(&pending).Error; e != nil {
				return e
			}
			if !resellerHasSlot(r.MaxClients, n, pending, in.RequestID != 0) {
				return errResellerDenied
			}
			if in.RequestID != 0 {
				var req yakouResellerRequest
				if e = tx.Raw("SELECT id,reseller_id,email,domain,status,package_id FROM yakou_reseller_requests WHERE id=? AND reseller_id=? FOR UPDATE", in.RequestID, id).Scan(&req).Error; e != nil {
					return e
				}
				if req.ID == 0 || req.Status != "pending" || !strings.EqualFold(req.Email, u.Email) {
					return errResellerDenied
				}
				if e = resellerPackageAllowed(tx, r, req.PackageID); e != nil {
					return e
				}
				if req.PackageID != nil && (u.PackageID == nil || *req.PackageID != *u.PackageID) {
					return errResellerDenied
				}
				if e = tx.Exec("UPDATE yakou_reseller_requests SET status='approved' WHERE id=?", req.ID).Error; e != nil {
					return e
				}
			}
			if e = tx.Table("yakou_reseller_clients").Where("client_id=?", in.ClientID).Count(&n).Error; e != nil {
				return e
			}
			if n > 0 {
				return errResellerDenied
			}
			return tx.Exec("INSERT INTO yakou_reseller_clients(client_id,reseller_id) VALUES(?,?)", in.ClientID, id).Error
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
	a.DELETE("/:id/clients/:client", func(c *gin.Context) {
		if !resellerID(c.Param("id")) || !resellerID(c.Param("client")) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		if e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			if e := tx.Exec("DELETE FROM yakou_reseller_clients WHERE reseller_id=? AND client_id=?", c.Param("id"), c.Param("client")).Error; e != nil {
				return e
			}
			return tx.Exec("UPDATE yakou_reseller_actions SET status='cancelled',resolved_at=NOW(6) WHERE reseller_id=? AND client_id=? AND status='pending'", c.Param("id"), c.Param("client")).Error
		}); e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(204)
	})
	a.POST("/requests/:id/reject", func(c *gin.Context) {
		if !resellerRequestID(c.Param("id")) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		r := db.WithContext(c.Request.Context()).Exec("UPDATE yakou_reseller_requests SET status='rejected' WHERE id=? AND status='pending'", c.Param("id"))
		if r.Error != nil {
			resellerFailure(c, r.Error)
			return
		}
		if r.RowsAffected != 1 {
			c.JSON(409, gin.H{"error": "reseller_conflict"})
			return
		}
		c.Status(204)
	})
	t := g.Group("/me/yakou-reseller", resellerGuard(db, false, demo))
	registerResellerPro(a, t, db)
	t.GET("/access", func(c *gin.Context) {
		var n int64
		if e := db.WithContext(c.Request.Context()).Table("yakou_resellers").Where("user_id=? AND enabled=1", ginctx.Claims(c).UserID).Count(&n).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"enabled": n == 1})
	})
	t.GET("", func(c *gin.Context) {
		id := ginctx.Claims(c).UserID
		q := db.WithContext(c.Request.Context())
		var r yakouReseller
		if e := q.Table("yakou_resellers").Where("user_id=? AND enabled=1", id).Take(&r).Error; e != nil {
			if errors.Is(e, gorm.ErrRecordNotFound) {
				c.JSON(403, gin.H{"error": "reseller_disabled"})
				return
			}
			resellerFailure(c, e)
			return
		}
		clients := make([]yakouResellerClient, 0)
		requests := make([]yakouResellerRequest, 0)
		if e := q.Raw("SELECT u.id,m.reseller_id,u.username,u.email,u.suspended,u.package_id FROM yakou_reseller_clients m JOIN users u ON u.id=m.client_id WHERE m.reseller_id=? AND u.is_admin=0 ORDER BY u.id", id).Scan(&clients).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		if e := q.Table("yakou_reseller_requests").Where("reseller_id=?", id).Order("CASE WHEN status='pending' THEN 0 ELSE 1 END, id DESC").Limit(200).Find(&requests).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		var pending int64
		if e := q.Table("yakou_reseller_requests").Where("reseller_id=? AND status=?", id, "pending").Count(&pending).Error; e != nil {
			resellerFailure(c, e)
			return
		}
		c.JSON(200, gin.H{"reseller": r, "clients": clients, "requests": requests, "stats": gin.H{"clients": len(clients), "pending": pending}})
	})
	t.POST("/requests/:id/cancel", func(c *gin.Context) {
		if !resellerRequestID(c.Param("id")) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		id := ginctx.Claims(c).UserID
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			if _, e := lockReseller(tx, id); e != nil {
				return e
			}
			r := tx.Exec("UPDATE yakou_reseller_requests SET status='cancelled' WHERE id=? AND reseller_id=? AND status='pending'", c.Param("id"), id)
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
		c.Status(204)
	})

	t.POST("/requests", func(c *gin.Context) {
		id := ginctx.Claims(c).UserID
		var in struct {
			Email     string  `json:"email"`
			Domain    string  `json:"domain"`
			PackageID *string `json:"package_id"`
		}
		if c.ShouldBindJSON(&in) != nil {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		in.Email = strings.TrimSpace(in.Email)
		in.Domain = strings.ToLower(strings.TrimSpace(in.Domain))
		if !resellerInput(in.Email, in.Domain) {
			c.JSON(400, gin.H{"error": "invalid_input"})
			return
		}
		e := db.WithContext(c.Request.Context()).Transaction(func(tx *gorm.DB) error {
			r, e := lockReseller(tx, id)
			if e != nil {
				return e
			}
			if in.PackageID != nil && !r.PackagesRestricted {
				return errResellerDenied
			}
			if e := resellerPackageAllowed(tx, r, in.PackageID); e != nil {
				return e
			}
			var n, p int64
			if e = tx.Table("yakou_reseller_clients").Where("reseller_id=?", id).Count(&n).Error; e != nil {
				return e
			}
			if e = tx.Table("yakou_reseller_requests").Where("reseller_id=? AND status='pending'", id).Count(&p).Error; e != nil {
				return e
			}
			var duplicate int64
			if e = tx.Table("yakou_reseller_requests").Where("reseller_id=? AND status='pending' AND (email=? OR domain=?)", id, in.Email, in.Domain).Count(&duplicate).Error; e != nil {
				return e
			}
			if duplicate > 0 || !resellerHasSlot(r.MaxClients, n, p, false) || p >= 20 {
				return errResellerDenied
			}
			return tx.Exec("INSERT INTO yakou_reseller_requests(reseller_id,email,domain,package_id) VALUES(?,?,?,?)", id, in.Email, in.Domain, in.PackageID).Error
		})
		if e != nil {
			resellerFailure(c, e)
			return
		}
		c.Status(201)
	})
}
