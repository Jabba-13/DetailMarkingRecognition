import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_explicit_config_values_and_hidden_secrets(settings):
    assert settings.ACCESS_MINUTES == 120
    assert settings.REFRESH_DAYS == 7
    assert settings.LDAP_PORT == 636
    assert settings.LDAP_SECURITY == "ldaps"
    assert settings.LDAP_USER_ATTR == "sAMAccountName"
    assert settings.LOGIN_MAX_ATTEMPTS == 3
    assert settings.LOGIN_BLOCK_SECONDS == 600
    assert "test-key" not in repr(settings)
    assert "service-password" not in repr(settings)


@pytest.mark.parametrize(
    "field,value",
    [
        ("LDAP_SECURITY", "ldap"),
        ("LDAP_SECURITY", "starttls"),
        ("LDAP_USER_ATTR", "uid)(objectClass=*"),
        ("SECRET_KEY", "short"),
        ("SECRET_KEY", " " * 32),
        ("LDAP_SERVER", "ldap://directory.example.local"),
        ("LDAP_TIMEOUT_S", 0),
    ],
)
def test_invalid_config_is_rejected(settings, field, value):
    values = settings.model_dump()
    values[field] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_environment_overrides_dotenv(settings, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("ACCESS_MINUTES=60\nDOCKER_IMAGE_BACKEND=ignored\n")
    values = settings.model_dump()
    del values["ACCESS_MINUTES"]
    monkeypatch.setenv("ACCESS_MINUTES", "120")
    assert Settings(_env_file=env_file, **values).ACCESS_MINUTES == 120


def test_missing_required_setting_stops_startup(settings, monkeypatch):
    values = settings.model_dump()
    del values["ACCESS_MINUTES"]
    monkeypatch.delenv("ACCESS_MINUTES", raising=False)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **values)
    assert any(
        item["loc"] == ("ACCESS_MINUTES",) and item["type"] == "missing"
        for item in error.value.errors()
    )


def test_s3_buckets_csv_and_hidden_credentials(settings):
    values = settings.model_dump()
    values["S3_BUCKETS"] = "products-marks-uploads, products-marks-backups"
    configured = Settings(_env_file=None, **values)
    assert configured.S3_BUCKETS == ("products-marks-uploads", "products-marks-backups")
    assert "test-access-key" not in repr(configured)
    assert "test-secret-key" not in repr(configured)


@pytest.mark.parametrize(
    "field,value",
    [
        ("S3_ENDPOINT", "http://s3.local"),
        ("S3_ENDPOINT", "https://user:password@s3.local"),
        ("S3_BUCKETS", "uploads,,backups"),
        ("S3_BUCKETS", "uploads,uploads"),
        ("EXPORT_TIMEZONE", "No/Such_Zone"),
    ],
)
def test_s3_and_export_config_rejects_invalid_values(settings, field, value):
    values = settings.model_dump()
    values[field] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
