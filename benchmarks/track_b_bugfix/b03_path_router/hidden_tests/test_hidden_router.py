from router import Router


def test_trailing_slash_normalization():
    r = Router()
    r.add_route("GET", "/users/", "list_users")
    r.add_route("GET", "/", "root")
    assert r.resolve("GET", "/users") == ("list_users", {})
    assert r.resolve("GET", "/users/") == ("list_users", {})
    assert r.resolve("GET", "/") == ("root", {})


def test_static_precedence_over_param_regardless_of_order():
    r = Router()
    r.add_route("GET", "/users/:id", "user_by_id")
    r.add_route("GET", "/users/me", "current_user")
    r.add_route("GET", "/users/:id/settings", "user_settings")
    r.add_route("GET", "/users/admin/settings", "admin_settings")

    assert r.resolve("GET", "/users/me") == ("current_user", {})
    assert r.resolve("GET", "/users/123") == ("user_by_id", {"id": "123"})
    assert r.resolve("GET", "/users/admin/settings") == ("admin_settings", {})
    assert r.resolve("GET", "/users/99/settings") == ("user_settings", {"id": "99"})
