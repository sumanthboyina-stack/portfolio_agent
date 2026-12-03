"""auth_users_db.get_user_by_id: the read-only lookup behind the API's 300 s session re-check."""
import portfolio_agent.tools.db as db_module
from portfolio_agent.tools import auth_users_db


def test_get_user_by_id_is_read_only_and_reports_disabled_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "t.db")
    u = auth_users_db.invite_user("a@example.test", owner="owner-a")
    got = auth_users_db.get_user_by_id(u.id)
    assert got is not None and got.owner == "owner-a" and got.enabled and got.issuer is None and got.last_login_at is None
    assert auth_users_db.get_user_by_id(u.id).last_login_at is None      # reading never bumps last_login_at / binds an identity
    auth_users_db.disable_user("a@example.test")
    assert auth_users_db.get_user_by_id(u.id).enabled is False           # the caller decides; disabled is returned, not hidden
    assert auth_users_db.get_user_by_id(99999) is None
