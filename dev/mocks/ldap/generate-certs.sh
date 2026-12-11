#!/usr/bin/env bash
# Запускать из корня репозитория. Общий dev CA для LDAP и MinIO.
set -euo pipefail
cert_dir="${1:-dev/.cache/ldap}"
mkdir -p "$cert_dir"
if [[ -f "$cert_dir/ca.crt" && -f "$cert_dir/server.crt" && -f "$cert_dir/server.key" ]]; then
    echo "Dev LDAP certificates already exist in $cert_dir"
else
    umask 077
    if [[ ! -f "$cert_dir/ca.crt" && ! -f "$cert_dir/ca.key" ]]; then
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -keyout "$cert_dir/ca.key" -out "$cert_dir/ca.crt" \
        -subj '/CN=DMR development CA' \
        -addext 'basicConstraints=critical,CA:TRUE' \
        -addext 'keyUsage=critical,keyCertSign,cRLSign'
    fi
    openssl req -new -newkey rsa:2048 -nodes \
        -keyout "$cert_dir/server.key" -out "$cert_dir/server.csr" \
        -subj '/CN=ldap'
    cat > "$cert_dir/server.ext" <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:ldap,DNS:localhost,IP:127.0.0.1
EOF
    openssl x509 -req -days 365 -in "$cert_dir/server.csr" \
        -CA "$cert_dir/ca.crt" -CAkey "$cert_dir/ca.key" -CAcreateserial \
        -out "$cert_dir/server.crt" -extfile "$cert_dir/server.ext"
    # OpenLDAP работает от непривилегированного пользователя контейнера.
    # Открываем чтение только ключа тестового сервера, ключ CA остаётся 0600.
    chmod 755 "$cert_dir"
    chmod 644 "$cert_dir/ca.crt" "$cert_dir/server.crt" "$cert_dir/server.key"
fi

# MinIO использует тот же доверенный CA и отдельный серверный сертификат.
s3_cert_dir="$(dirname "$cert_dir")/s3"
mkdir -p "$s3_cert_dir"
if [[ -f "$s3_cert_dir/public.crt" && -f "$s3_cert_dir/private.key" ]]; then
    echo "Dev S3 certificates already exist in $s3_cert_dir"
    exit 0
fi
umask 077
openssl req -new -newkey rsa:2048 -nodes \
    -keyout "$s3_cert_dir/private.key" -out "$s3_cert_dir/server.csr" \
    -subj '/CN=s3'
cat > "$s3_cert_dir/server.ext" <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:s3,DNS:localhost,IP:127.0.0.1
EOF
openssl x509 -req -days 365 -in "$s3_cert_dir/server.csr" \
    -CA "$cert_dir/ca.crt" -CAkey "$cert_dir/ca.key" -CAcreateserial \
    -out "$s3_cert_dir/public.crt" -extfile "$s3_cert_dir/server.ext"
chmod 755 "$s3_cert_dir"
chmod 644 "$s3_cert_dir/public.crt" "$s3_cert_dir/private.key"
