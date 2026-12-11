"""Подключение к Active Directory по LDAPS и проверка учётных данных."""

import logging
import ssl

from ldap3 import NONE, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from app.core.config import Settings
from app.core.exceptions import ApiError

logger = logging.getLogger(__name__)


def ldap_server(settings: Settings) -> Server:
    """LDAPS с проверкой CA и имени сервера из production-настроек."""
    names = [name.strip() for name in settings.LDAP_CERT_NAMES.split(",") if name.strip()]
    tls = Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_file=str(settings.LDAP_CA_CERT),
        valid_names=names or None,
        sni=settings.LDAP_SERVER,
    )
    return Server(
        settings.LDAP_SERVER,
        port=settings.LDAP_PORT,
        use_ssl=True,
        tls=tls,
        get_info=NONE,
        connect_timeout=settings.LDAP_TIMEOUT_S,
    )


def authenticate_ldap(settings: Settings, username: str, password: str) -> str | None:
    """Вернуть логин AD при верном пароле, None при отказе, 503 при сбое AD."""
    if not username.strip() or not password:
        return None

    service_connection = None
    user_connection = None
    try:
        server = ldap_server(settings)
        service_connection = Connection(
            server,
            user=settings.LDAP_BIND_USER,
            password=settings.LDAP_BIND_PASSWORD.get_secret_value(),
            receive_timeout=settings.LDAP_TIMEOUT_S,
            auto_referrals=False,
            read_only=True,
        )
        if not service_connection.bind():
            logger.warning("AD service bind failed")
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        # Значение пользователя экранируется, чтобы оно не стало частью LDAP-фильтра.
        login_filter = (
            f"(&(objectClass={settings.LDAP_OBJECT_CLASS})"
            f"({settings.LDAP_USER_ATTR}={escape_filter_chars(username.strip())}))"
        )
        service_connection.search(
            settings.LDAP_SEARCH_BASE,
            login_filter,
            search_scope=SUBTREE,
            attributes=[settings.LDAP_USER_ATTR],
            size_limit=2,
            time_limit=settings.LDAP_TIMEOUT_S,
        )
        if service_connection.result.get("result") != 0:
            logger.warning("AD user search failed")
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        users = [
            item for item in service_connection.response if item.get("type") == "searchResEntry"
        ]
        if not users:
            return None
        if len(users) != 1:
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        user = users[0]
        ad_login = user["attributes"].get(settings.LDAP_USER_ATTR)
        if isinstance(ad_login, list):
            ad_login = ad_login[0] if len(ad_login) == 1 else None
        if not user.get("dn") or not isinstance(ad_login, str) or not ad_login.strip():
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        # Отдельное соединение проверяет именно пароль найденного пользователя.
        user_connection = Connection(
            server,
            user=user["dn"],
            password=password,
            receive_timeout=settings.LDAP_TIMEOUT_S,
            auto_referrals=False,
            read_only=True,
        )
        if not user_connection.bind():
            if user_connection.result.get("result") in (49, 32):
                return None
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")
        return ad_login.strip().casefold()
    except (LDAPException, OSError) as error:
        logger.warning("AD connection failed: %s", type(error).__name__)
        raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна") from error
    finally:
        for connection in (user_connection, service_connection):
            if connection is not None:
                try:
                    connection.unbind()
                except (LDAPException, OSError):
                    pass
