import ssl
from unittest.mock import Mock

import pytest
from ldap3.core.exceptions import LDAPSocketOpenError

from app.core.exceptions import ApiError
from app.integrations import ldap as module
from app.integrations.ldap import authenticate_ldap, ldap_server


@pytest.fixture
def connections(settings, monkeypatch):
    service = Mock()
    service.bind.return_value = True
    service.result = {"result": 0}
    service.response = [
        {
            "type": "searchResEntry",
            "dn": "cn=operator,dc=example,dc=local",
            "attributes": {settings.LDAP_USER_ATTR: ["Operator"]},
        }
    ]
    user = Mock()
    user.bind.return_value = True
    factory = Mock(side_effect=[service, user])
    monkeypatch.setattr(module, "ldap_server", lambda settings: object())
    monkeypatch.setattr(module, "Connection", factory)
    return service, user, factory


def test_ldap_uses_service_search_and_separate_user_bind(settings, connections):
    service, user, factory = connections
    assert authenticate_ldap(settings, "operator", "user-password") == "operator"
    assert factory.call_args_list[0].kwargs["user"] == settings.LDAP_BIND_USER
    assert factory.call_args_list[1].kwargs["user"] == service.response[0]["dn"]
    assert factory.call_args_list[1].kwargs["password"] == "user-password"
    assert factory.call_args_list[0].kwargs["auto_referrals"] is False
    service.unbind.assert_called_once()
    user.unbind.assert_called_once()


def test_ldap_filter_escapes_user_input(settings, connections):
    service, _, _ = connections
    authenticate_ldap(settings, "operator*)(uid=*)", "user-password")
    search_filter = service.search.call_args.args[1]
    assert r"operator\2a\29\28uid=\2a\29" in search_filter


def test_empty_password_never_attempts_bind(settings, connections):
    _, _, factory = connections
    assert authenticate_ldap(settings, "operator", "") is None
    factory.assert_not_called()


def test_wrong_user_password(settings, connections):
    _, user, _ = connections
    user.bind.return_value = False
    user.result = {"result": 49}
    assert authenticate_ldap(settings, "operator", "wrong") is None
    user.unbind.assert_called_once()


def test_invalid_service_credentials_are_outage(settings, connections):
    service, _, _ = connections
    service.bind.return_value = False
    service.result = {"result": 49}
    with pytest.raises(ApiError) as error:
        authenticate_ldap(settings, "operator", "user-password")
    assert error.value.status_code == 503


def test_unknown_user(settings, connections):
    service, _, factory = connections
    service.response = []
    assert authenticate_ldap(settings, "operator", "user-password") is None
    assert factory.call_count == 1


def test_ambiguous_user(settings, connections):
    service, _, _ = connections
    service.response *= 2
    with pytest.raises(ApiError) as error:
        authenticate_ldap(settings, "operator", "user-password")
    assert error.value.status_code == 503


def test_ldap_connection_failure(settings, connections):
    service, _, _ = connections
    service.bind.side_effect = LDAPSocketOpenError("connection failed")
    with pytest.raises(ApiError) as error:
        authenticate_ldap(settings, "operator", "user-password")
    assert error.value.status_code == 503
    service.unbind.assert_called_once()


def test_user_connection_failure_closes_both_connections(settings, connections):
    service, user, _ = connections
    user.bind.side_effect = LDAPSocketOpenError("connection failed")
    with pytest.raises(ApiError) as error:
        authenticate_ldap(settings, "operator", "user-password")
    assert error.value.status_code == 503
    service.unbind.assert_called_once()
    user.unbind.assert_called_once()


def test_tls_requires_ca_and_verifies_server_name(settings, tmp_path):
    cert = tmp_path / "ca.crt"
    cert.write_text("test certificate placeholder")
    settings.LDAP_CA_CERT = cert
    server = ldap_server(settings)
    assert server.ssl is True
    assert server.tls.validate == ssl.CERT_REQUIRED
    assert server.tls.ca_certs_file == str(cert)
    assert server.tls.sni == "ldap"
