import bottle


@bottle.route("/")
def index():
    return "Hello from Bottle on YakouPanel."


# gunicorn serves the module-level WSGI application (app:app).
app = bottle.default_app()
