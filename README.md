# Starter Kit FastAPI + MariaDB + Kong

Starter kit per fitur, dengan CRUD `products`, transaksi eksplisit, identitas dari Kong,
response/error terpusat, log JSON, dan migrasi async.

**Status: dependency sudah dipin dan diuji pada Python 3.15.2, macOS arm64.** Setelah perbaikan
keamanan, `pip check`, Ruff, mypy strict, serta **134 test** (128 unit + 6 MariaDB) lolos;
coverage **99,63%**. Upgrade dan downgrade pada `starter_test` juga berhasil. Pengujian MariaDB
dijalankan dari terminal pengguna karena sandbox membatasi akses Docker.
`requirements.txt` memuat 22 pin runtime dan `requirements-dev.txt` memuat 27 pin development
beserta include runtime. Lihat batas pemeriksaan di bagian verifikasi.

## Quick start

Prasyarat: Python 3.15, pip, Docker Engine dan Compose v2, akses PyPI serta registry image.

```sh
cp .env.example .env
make venv
make install-dev
```

Jika `asyncmy` mengalami **build error atau tidak menyediakan distribusi untuk Python 3.15**,
ikuti bagian kompatibilitas. Kegagalan DNS/network bukan bukti ketidakcocokan driver.

Jalankan database test dan verifikasi sebelum memakai starter kit sebagai baseline:

```sh
make format
make lint
make typecheck
make test
make test-integration
```

`make test-integration` memvalidasi URL database terlebih dahulu, menyalakan MariaDB 11.8
di `127.0.0.1:3307`, menjalankan upgrade,
seluruh test dengan coverage minimum 85%, lalu downgrade pada database `starter_test`.
Database test dipisahkan dari database aplikasi. Jangan arahkan perintah ini ke database berisi data penting.
Service MariaDB test tetap hidup agar kegagalan dapat diperiksa; hentikan sesudah selesai:

```sh
docker compose -f docker-compose.test.yml down
```

Untuk menghasilkan pin dari instalasi **Python 3.15 yang bersih**:

```sh
docker compose -f docker-compose.test.yml up -d --wait
TEST_DATABASE_URL='mariadb+asyncmy://test:test-password@127.0.0.1:3307/starter_test?charset=utf8mb4' \
  sh scripts/lock-dependencies.sh
```

Script membuat venv sementara dengan pip, memasang runtime lalu development dependencies,
menjalankan `pip check`, Ruff, mypy strict, serta seluruh test. Hanya sesudah semuanya lolos,
hasil `pip freeze` ditulis ke `requirements.txt` dan `requirements-dev.txt`, termasuk dependency
transitif. Development dependencies tetap menyertakan `-r requirements.txt`. Review diff pin,
lalu uji kembali `pip install -r requirements-dev.txt` pada venv Python 3.15 baru.

Compose project ini hanya menjalankan `app` dan `migrate`. MariaDB dan Kong dikelola oleh
Compose infrastruktur Anda. Sebelum menjalankan aplikasi:

1. Isi `DATABASE_URL` dengan user/database khusus servis ini yang sudah dibuat di MariaDB.
2. Isi `GATEWAY_SHARED_SECRET` dengan secret yang sama dengan konfigurasi Kong.
3. Isi `GATEWAY_NETWORK` dan `DATABASE_NETWORK` sesuai network Docker infrastruktur yang sudah ada.
4. Pastikan MariaDB siap menerima koneksi dan Kong terhubung ke network gateway tersebut.
5. Tambahkan service/route pada Kong seperti panduan deployment di bawah.

`gateway-net` dan `database-net` di `.env.example` hanya contoh nama, bukan network yang otomatis
dibuat project ini. Compose menolak startup jika URL database atau shared secret kosong.
Sesuaikan alamat/port Kong pada contoh curl berikut dengan gateway Anda; contoh hostname route
adalah `products.example.test`:

```sh
make up
curl -i -H 'Host: products.example.test' http://localhost:8000/health/live
curl -i -H 'Host: products.example.test' http://localhost:8000/health/ready
curl -i -H 'Host: products.example.test' http://localhost:8000/api/v1/products
curl -i -H 'Host: products.example.test' -H 'apikey: YOUR_API_KEY' http://localhost:8000/api/v1/products
curl -i -X POST http://localhost:8000/api/v1/products \
  -H 'Host: products.example.test' -H 'apikey: YOUR_API_KEY' -H 'Content-Type: application/json' \
  -d '{"sku":"SKU-001","name":"Example","price":"12500.00","stock":10}'
```

Permintaan tanpa API key harus ditolak **oleh Kong**; permintaan dengan API key harus mencapai
servis dan menghasilkan envelope sukses. Gunakan credential yang dikelola pada Kong Anda.
Password pada `.env.example` adalah placeholder dan shared secret sengaja dikosongkan.
Aplikasi tidak membutuhkan password root MariaDB maupun API key consumer untuk startup.
Generate shared secret, misalnya dengan `secrets.token_urlsafe(32)`, lalu simpan hanya di
konfigurasi privat Kong dan `.env` aplikasi. Pertahankan nilai yang sama pada keduanya.

Swagger tersedia melalui hostname servis yang dipasang di Kong, path `/docs`, tanpa consumer.
Contoh URL setelah DNS disiapkan: `https://products.example.test/docs`. API key dapat dikirim
melalui curl atau API client; backend tidak menyediakan login/token verification.

Compose default tidak mempublikasikan port app. Kong existing menjadi pintu masuk HTTP.
`migrate` adalah proses satu kali sebelum app dimulai. Engine ditutup
saat shutdown; Uvicorn diberi waktu 25 detik untuk menyelesaikan request dan Compose 35 detik
sebelum menghentikan container. Jumlah worker melalui `WEB_CONCURRENCY`.

Untuk menjalankan app langsung saat development, nyalakan MariaDB test, lalu:

```sh
DATABASE_URL='mariadb+asyncmy://test:test-password@127.0.0.1:3307/starter_test?charset=utf8mb4' make migrate
APP_ENV=local AUTH_DEV_BYPASS=true \
DATABASE_URL='mariadb+asyncmy://test:test-password@127.0.0.1:3307/starter_test?charset=utf8mb4' make run
```

Mode ini menggunakan port loopback 8001. Jangan aktifkan bypass di deployment bersama.
`make down` menghentikan app/migrate tanpa mengelola container, network external, atau volume
database dari Compose infrastruktur.

## Deployment: satu host sekarang, host terpisah nanti

Kontrak koneksi tetap sama: app membaca `DATABASE_URL`; Kong mengakses alamat upstream app.
Tidak ada IP server yang ditanam dalam kode Python.

| Koneksi | Pada host Docker yang sama | Pada host terpisah |
|---|---|---|
| Kong → app | `http://products-api:8000` pada network gateway | DNS/IP privat host app dan port yang dipublikasikan |
| App → MariaDB | Alias MariaDB, port container 3306 | DNS/IP privat MariaDB dan port yang dapat dijangkau |
| Network Compose | Dua external network existing | Bridge lokal dengan akses ke jaringan privat/VPN |
| Port app ke host | Tidak dipublikasikan | Bind hanya ke IP privat/VPN yang dipilih |

**Satu host.** Hubungkan container Kong ke `GATEWAY_NETWORK` dan MariaDB ke `DATABASE_NETWORK`
melalui Compose infrastruktur masing-masing. App bergabung ke kedua network; migrate hanya
ke network database. Kedua network harus sudah ada; tidak perlu membuat network baru bila
infrastruktur sudah menyediakannya. Ini mengikuti pola
[external network antar-Compose](https://docs.docker.com/compose/how-tos/networking/).

Gunakan `APP_NETWORK_ALIAS` yang unik, default `products-api`, sebagai hostname upstream Kong.
Jangan memakai alias generik `app` untuk upstream karena beberapa project bisa memiliki service
bernama sama. Bila starter kit di-clone untuk servis lain, sesuaikan juga nama project/image
Compose, alias, nama entitas Kong, hostname route, dan database/user milik servis tersebut.

Ketersediaan MariaDB existing tidak bisa diatur dengan `depends_on` lintas project. Jalankan
infrastruktur terlebih dahulu. Jika koneksi/migrasi gagal, app tidak dimulai; periksa
`docker compose logs migrate`, perbaiki koneksi, lalu jalankan `make up` kembali. Jangan mengulang
migrasi yang gagal akibat DDL tanpa memeriksa kondisi schema aktual.

**Kong existing.** `kong/kong.yml` adalah referensi untuk digabungkan ke konfigurasi Anda.
Ganti `products.example.test`, upstream, serta placeholder `__GATEWAY_SHARED_SECRET__` dan
`__KONG_DEMO_API_KEY__`. Placeholder tersebut tidak dirender otomatis oleh project ini.
Consumer demo bersifat opsional; gunakan consumer/auth plugin existing bila sudah tersedia.
Pastikan plugin tersebut meneruskan identitas/grup sesuai kontrak header app.

- DB-less: gabungkan entitas ke konfigurasi lengkap existing, validasi, lalu reload. Jangan
  mengunggah file contoh ini sebagai pengganti seluruh konfigurasi karena reload deklaratif
  [menggantikan seluruh konfigurasi](https://developer.konghq.com/gateway/db-less-mode/).
- Database-backed: tambahkan service, route, dan plugin lewat mekanisme pengelolaan Kong Anda.
  Terapkan auth sebelum route dibuka untuk trafik.

Contoh memakai kondisi `hosts` dan `paths` pada setiap route, termasuk health/docs, agar route
umum tidak mengambil request aplikasi lain. `correlation-id` dipasang pada service produk,
bukan secara global. Jika plugin setara sudah dikelola pada Kong Anda, sesuaikan cakupannya.
Project ini tidak menyalakan ulang atau mengubah Kong existing secara otomatis.

**Host terpisah.** File `docker-compose.remote.yml` adalah override opsional untuk saat Kong
dan MariaDB diakses lewat jaringan privat, bukan Docker DNS lintas project. Memerlukan Compose
2.24.4+ untuk `!override`; network external diganti seluruhnya dengan bridge lokal. Pastikan
host/container dapat menjangkau MariaDB lewat routing/VPN dan grant user DB sesuai sumber koneksi.

1. Ubah `DATABASE_URL` ke DNS/IP privat MariaDB. `localhost` di dalam container menunjuk container
   itu sendiri, dan alias Docker pada host lama tidak otomatis tersedia di host lain.
2. Isi `APP_BIND_IP` dengan alamat privat/VPN yang benar-benar dimiliki host app; opsional
   `APP_BIND_PORT` (default 8000). Override menolak konfigurasi bila IP belum diisi.
3. Ubah upstream Kong ke `http://<DNS-privat-app>:<APP_BIND_PORT>`.
4. Batasi trafik masuk ke port app dari host Kong dan ke MariaDB dari host app. Gunakan jaringan
   privat yang dipercaya atau VPN terenkripsi; shared secret mengautentikasi gateway, bukan
   mengenkripsi data dalam perjalanan. Jangan membuka koneksi HTTP/database ini ke internet.

Setelah nilai tersebut diisi pada `.env`, gunakan pasangan file yang sama untuk seluruh operasi:

```sh
docker compose -f docker-compose.yml -f docker-compose.remote.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.remote.yml up -d --build --wait
docker compose -f docker-compose.yml -f docker-compose.remote.yml down
```

Saat transisi sebagian, gunakan pola yang sesuai untuk setiap koneksi: jika hanya MariaDB
berpindah, Compose default tetap bisa dipakai dengan URL baru asalkan network database memiliki
jalur keluar. Jika hanya Kong berpindah, override remote memerlukan MariaDB juga dijangkau lewat
alamat privat host-nya, atau sesuaikan network app/migrate untuk mempertahankan network database
lokal. Tidak perlu menambah discovery service atau orkestrator untuk kedua skenario ini.

## Struktur dan aturan layer

```text
app/
  main.py                  factory dan lifespan
  core/                    settings, logging, identitas gateway
  db/                      Base/mixins, engine, UnitOfWork
  shared/                  response, error, middleware, pagination, repository, health
  modules/products/        models, schemas, repository, service, dependencies, router
  api/                     router v1, health, wiring dependencies
migrations/                template Alembic async dan revisi products
tests/unit/                service fake, API, auth, config, transaksi, observability
tests/integration/         API/repository dengan MariaDB asli
kong/                      referensi konfigurasi untuk Kong existing
scripts/                   pin dependency setelah verifikasi
```

Alur: **router → service → repository → model**. Router menangani HTTP dan DTO; service memutuskan
aturan bisnis dan commit; repository adalah satu-satunya layer aplikasi yang mengeksekusi query.
`dependencies.py` menghubungkan session dan komponen. Service memakai `AppException` dan tidak
mengimpor HTTPException. Health memakai service/repository sendiri melalui dependency wiring.

UnitOfWork membuka satu session per request. `commit()` wajib dipanggil service secara eksplisit.
Keluar dari context selalu melakukan rollback transaksi yang masih terbuka dan menutup session,
termasuk ketika flush/commit/validasi response gagal. Yield dependency tidak melakukan commit.
`expire_on_commit=False` menghindari implicit async IO ketika membaca hasil commit.

`BaseRepository[T: Base]` menyediakan `get`, `get_by_public_id`, `get_by`, `exists`, `paginate`,
`add`, `update`, `soft_delete`, dan `hard_delete`. Query umum mengecualikan soft-deleted rows.
Repository produk punya pemeriksaan SKU khusus yang **termasuk** baris soft-deleted, mengikuti
unique constraint database. Pemeriksaan awal service menghasilkan `SKU_ALREADY_EXISTS`; race
condition yang mencapai unique constraint menghasilkan `DUPLICATE_ENTRY`.

## Kontrak products

| Method | URL | Akses | Hasil |
|---|---|---|---|
| POST | `/api/v1/products` | consumer + `products:write` | 201 |
| GET | `/api/v1/products` | consumer | list + pagination |
| GET | `/api/v1/products/{public_id}` | consumer | satu produk |
| PATCH | `/api/v1/products/{public_id}` | consumer + `products:write` | update sebagian |
| DELETE | `/api/v1/products/{public_id}` | consumer + `products:write` | soft delete, 200 |

POST/GET collection juga menerima trailing slash tanpa redirect. Filter: `is_active`,
`min_price`, `max_price`, `q` pada name/SKU; `page >= 1`, `1 <= size <= 100`. Sort yang tersedia:
`name`, `price`, `created_at`, dengan prefix `-` untuk descending. Default `-created_at`;
internal ID menjadi pengurutan sekunder agar pagination deterministik. Search memperlakukan
`%` dan `_` sebagai karakter literal, bukan wildcard SQL.

Harga memakai `Decimal`, `DECIMAL(12,2)` di DB, dan string dua digit desimal pada JSON.
Kirim harga sebagai string; float JSON ditolak untuk menghindari presisi ambigu. Batas harga
`9999999999.99`; stock adalah integer 0–2147483647. Description dibatasi 16000 karakter agar aman
untuk kapasitas `TEXT` dengan karakter utf8mb4. Database juga memeriksa price/stock nonnegatif.

Body HTTP dibatasi **256 KiB (262144 byte)** sebelum parsing JSON. Middleware memeriksa
`Content-Length` untuk penolakan awal dan tetap menghitung byte aktual, termasuk request
bertahap tanpa header tersebut. Body melebihi batas menghasilkan `413 REQUEST_TOO_LARGE`;
`Content-Length` tidak valid atau duplikat menghasilkan `400 BAD_REQUEST`. Respons tetap
memiliki envelope, request ID, dan header CORS bila origin diizinkan. Field teks maksimum
products dengan Unicode ter-escape berukuran 195276 byte dan tetap diterima. Contoh route
products di `kong/kong.yml` memakai batas yang sama; penerapannya pada Kong existing dilakukan
melalui mekanisme pengelolaan infrastruktur Anda.

PATCH memakai `exclude_unset=True`: field yang dihilangkan dipertahankan, `description: null`
menghapus description, dan null untuk kolom wajib ditolak. PATCH kosong menghasilkan `EMPTY_UPDATE`.
`created_by` dan `updated_by` berasal dari consumer, bukan dari payload; extra fields ditolak.
PK BIGINT tidak diekspos. API menggunakan `public_id` UUIDv7 dari `uuid.uuid7()`.

Sukses:

```json
{"success":true,"message":"OK","data":[],"meta":{"page":1,"size":20,"total":0,"total_pages":0}}
```

Error:

```json
{"success":false,"message":"Request validation failed","error_code":"VALIDATION_ERROR","errors":[{"field":"price","message":"Input should be greater than or equal to 0","code":"greater_than_equal"}],"request_id":"request-example"}
```

Envelope berlaku untuk JSON API/health servis. Swagger, OpenAPI, dan response protokol CORS
menggunakan format standarnya. **Error yang ditolak Kong sebelum mencapai app memakai format Kong**;
tidak diubah menjadi envelope aplikasi. SQL/parameter tidak dikirim ke client. Log akses tidak
menyertakan query string, body, API key, atau shared secret.

## Error codes

| Status | error_code | Sumber |
|---|---|---|
| 400 | `BAD_REQUEST`, `INVALID_SORT` | request/domain, sort repository |
| 401 | `UNAUTHORIZED` | consumer tidak ada/anonymous |
| 401 | `GATEWAY_UNTRUSTED` | secret salah, header ambigu/tidak valid |
| 403 | `FORBIDDEN` | grup wajib tidak lengkap |
| 404 | `NOT_FOUND`, `PRODUCT_NOT_FOUND` | resource/domain |
| 409 | `CONFLICT`, `SKU_ALREADY_EXISTS` | konflik bisnis |
| 409 | `DUPLICATE_ENTRY` | MariaDB 1062 |
| 409 | `FK_VIOLATION` | MariaDB 1451/1452 |
| 413 | `REQUEST_TOO_LARGE` | body HTTP melebihi 256 KiB sebelum parsing |
| 422 | `VALIDATION_ERROR` | validasi input Pydantic/FastAPI |
| 422 | `BUSINESS_RULE`, `EMPTY_UPDATE` | aturan bisnis |
| 503 | `SERVICE_UNAVAILABLE`, `DB_UNAVAILABLE` | readiness/OperationalError |
| 500 | `INTERNAL_ERROR` | exception lain atau integrity code tidak dikenal |
| sesuai HTTP | `HTTP_<status>` | termasuk route 404 dan method 405 |

Semua error servis membawa request ID yang sama dengan header `X-Request-ID`. Lokasi validasi
tidak menyertakan prefix `body`, `query`, `path`, `header`, atau `cookie`. Unknown exception dicatat
di log internal. Detail integrity/connection hanya berupa kode/jenis error agar data query tidak bocor.
Pesan validasi dan traceback konfigurasi Settings menyembunyikan nilai input, termasuk password
database dan shared secret, melalui `hide_input_in_errors=True`.

## Auth Kong dan trust boundary

1. Client mengirim header `apikey` ke Kong.
2. `key-auth` memvalidasi key dan mengisi identitas. Key dari query/body tidak diterima, dan API key
   dihapus sebelum request mencapai app.
3. ACL mengizinkan `products:write` atau `products:read` dan mengirim grup ke upstream.
   Consumer contoh mempunyai `products:write`. Consumer pembaca dapat ditambahkan dengan grup
   `products:read`; aplikasi tetap menolak operasi tulis untuk consumer tersebut.
4. `request-transformer` **menghapus lalu menambahkan** `X-Gateway-Secret`. `add` saja tidak cukup
   karena dapat mempertahankan header yang sudah dikirim client.
5. Aplikasi memeriksa secret memakai `hmac.compare_digest`, membaca consumer, dan melakukan
   pemeriksaan grup. Tidak ada verifikasi JWT/token/login di servis.

Header default diverifikasi terhadap dokumentasi resmi Kong melalui Context7:

| Header | Isi |
|---|---|
| `X-Consumer-ID` | ID consumer Kong |
| `X-Consumer-Username` | username jika tersedia |
| `X-Consumer-Custom-ID` | custom_id jika tersedia |
| `X-Credential-Identifier` | ID credential, bukan API key |
| `X-Anonymous-Consumer` | `true` untuk consumer anonymous |
| `X-Consumer-Groups` | daftar grup dipisahkan koma dari ACL |

Dokumentasi [Kong authentication headers](https://developer.konghq.com/gateway/pdk/reference/kong.service.request/)
menjelaskan pengisian/pembersihan header identitas dan credential. Dokumentasi
[ACL](https://developer.konghq.com/plugins/acl/) mensyaratkan `hide_groups_header: false` agar
`X-Consumer-Groups` diteruskan. Konfigurasi [Key Auth](https://developer.konghq.com/plugins/key-auth/)
dipasang pada route produk dalam contoh. Perilaku Kong existing perlu dibuktikan dengan smoke test live,
termasuk request yang memalsukan header consumer/group/secret.

`get_consumer()` mengembalikan identitas atau None, `require_consumer()` menolak consumer kosong
atau anonymous, dan `require_groups(*groups)` mengharuskan **semua** grup yang diminta. Header
identitas duplikat ditolak. ID audit dibatasi 255 karakter. Shared secret opsional di luar prod;
tanpanya, integritas header bergantung penuh pada isolasi jaringan dan konfigurasi gateway.

`AUTH_DEV_BYPASS=true` mengisi dummy consumer hanya untuk `APP_ENV=local`. Settings menolak startup
di environment lain. Di prod, debug harus false dan shared secret wajib diisi. Health/docs tidak
memerlukan consumer maupun secret. CORS kosong secara default; atur `CORS_ORIGINS` sebagai JSON
array bila app perlu menanganinya. Atur CORS di Kong juga bila browser harus menerima error yang
dibuat gateway.

Nama header dapat diubah melalui `GATEWAY_HEADER_*`. Sinkronkan konfigurasi plugin Kong jika
menggantinya. Demikian pula perubahan `API_PREFIX` harus diikuti perubahan route pada `kong/kong.yml`.

## Database dan migrasi

URL: `mariadb+asyncmy://user:pass@host:3306/db?charset=utf8mb4`. Password dengan karakter khusus
harus di-URL-encode. UTC disimpan sebagai `DATETIME(6)` tanpa timezone dan dikonversi kembali menjadi
datetime aware UTC. Session MariaDB disetel `time_zone='+00:00'`.

Engine menggunakan `pool_pre_ping`, pool size/overflow configurable dan recycle 300 detik.
MariaDB existing dikelola di luar project ini; Compose test memakai `wait_timeout=600`.
`DB_WAIT_TIMEOUT` adalah batas untuk validasi konfigurasi, bukan pengaturan server;
sesuaikan dengan server sebenarnya. Settings menolak recycle yang tidak lebih kecil dari batas ini.

Table options menggunakan `mariadb_engine`, `mariadb_charset`, dan `mariadb_collate` karena URL memakai
dialek `mariadb`. Pemeriksaan SQL offline membuktikan opsi `mysql_*` diabaikan dalam mode ini.
Constraint naming convention mencakup PK, FK, unique, check, dan index untuk migrasi deterministik.

```sh
make makemigration m="add product category"
make migrate
.venv/bin/alembic downgrade -1
```

Review migrasi hasil autogenerate sebelum menjalankannya. **DDL MariaDB tidak transaksional**;
buat satu perubahan logis per file migrasi dan siapkan backup/rollback data. Revisi awal hanya
membuat tabel products beserta constraint dan index-nya. Downgrade ke base menghapus tabel tersebut.
Jangan menjalankan downgrade verifikasi pada database aplikasi berisi data penting.

## Menambah modul

1. Buat `app/modules/<fitur>/` dan `__init__.py` dengan pola products.
2. Buat model turunan `Base`; gunakan tipe DB yang tepat dan constraint untuk invariant penting.
3. Buat schema Create/Update/Out/Filter. Gunakan `exclude_unset` pada PATCH, batasi field input,
   dan jangan ekspos internal ID.
4. Buat repository turunan `BaseRepository[Model]`; semua query khusus dan whitelist sort di sini.
5. Buat service yang menerima repository dan UnitOfWork; gunakan AppException dan commit eksplisit.
6. Buat dependency untuk merangkai repository/service di dalam UnitOfWork. Otorisasi lewat dependency
   consumer/grup, sementara identitas audit diteruskan ke service sebagai ID.
7. Buat router dengan `ApiResponse[Out]`, `ERROR_RESPONSES`, dan helper response terpusat.
8. Sertakan router di `app/api/v1.py` dan import model di `migrations/env.py` agar terdaftar di metadata.
9. Tambahkan route/plugin/grup yang sesuai di Kong dan buat migrasi menggunakan Alembic.
10. Tambahkan test service dengan fake repository serta test MariaDB untuk query, constraint, rollback,
    dan endpoint. Jalankan lint, format check, mypy, serta seluruh test sebelum memakai modul baru.

## Testing dan tooling

`make test` hanya menjalankan unit/API test dengan fake repository; tidak memerlukan DB.
`make test-integration` memakai MariaDB asli dan driver async, tanpa SQLite. Setiap API/repository
test berjalan dalam transaksi luar dengan savepoint; service tetap dapat commit, lalu fixture
me-rollback transaksi luar. FK test membuat tabel unik sementara secara logis dan membersihkannya
dalam `finally` karena DDL MariaDB tidak bisa di-rollback.

Jika `TEST_DATABASE_URL` tidak diisi, integration test dilewati secara eksplisit. Keberhasilan unit
test/coverage saja bukan kelulusan seluruh suite. Database test wajib memakai nama berakhiran `_test`.
`APP_ENV`, konfigurasi gateway, dan variabel aplikasi diisolasi pada unit test.

`scripts/check_test_database.py` menjadi validator bersama untuk Make, fixture integration,
dan script pin. URL harus memakai `mariadb+asyncmy` atau `mariadb+aiomysql`, database berakhiran
`_test`, dan hanya `charset=utf8mb4` pada query string. Parameter tambahan ditolak agar driver
tidak dapat mengalihkan database melalui opsi seperti `db`. Make memeriksa sebelum Docker/migrasi pertama
dan sebelum downgrade; script pin menjalankannya setelah pemasangan runtime, sebelum test
atau penulisan pin. Error validasi tidak mencetak URL/kredensial.

Target `make test-integration` dan script pin mengosongkan `PYTEST_ADDOPTS` untuk memastikan
filter dari terminal tidak melewatkan integration test. Untuk test terpilih, panggil pytest
langsung. Gunakan database/user yang memang khusus pengujian; akhiran nama bukan pengganti
pemisahan database dan hak akses.

`pyproject.toml` hanya mengonfigurasi Ruff, mypy strict, pytest dan coverage; dependency memakai
pip + venv. Instal hook dengan `.venv/bin/pre-commit install` setelah repo Git diinisialisasi.
Hook lokal memakai tool dari `.venv`, sehingga mengikuti pin yang sudah diverifikasi.

## Catatan Kompatibilitas

Target tetap **Python 3.15**, termasuk PEP 695, `type` alias dan UUIDv7 stdlib. Pin dihasilkan
oleh `scripts/lock-dependencies.sh` dari venv bersih Python 3.15.2 pada macOS arm64 setelah
`pip check`, Ruff, mypy strict, dan seluruh 93 test lolos. Driver `asyncmy==0.2.18` berhasil
menjalankan 6 integration test dengan MariaDB asli pada database khusus test. Pre-commit 4.7.0
sudah terpasang; hook Git dan kompatibilitas image Linux belum diuji.

Perbaikan untuk melewati pemeriksaan: import/format mengikuti Ruff, anotasi `__table_args__`
mengikuti `DeclarativeBase`, dan getter repository memakai hasil bertipe dari `scalars().first()`.
Query tetap menyaring soft-deleted rows dan mengembalikan objek pertama atau `None`.

SQLAlchemy dikunci ke **2.0.44**, versi yang terpasang saat pemeriksaan lokal, agar script pin
tidak memilih 2.1 melalui `--upgrade`. Rentang lama `>=2,<3` mengizinkan perubahan kontrak typing:
SQLAlchemy 2.0 memakai `Select[tuple[T]]`, sedangkan 2.1 memakai `Select[T]`. Versi 2.0.44 sudah
lolos seluruh pemeriksaan dalam venv bersih dan tersimpan bersama pin dependency transitif.

Jika instalasi pada platform lain membuktikan asyncmy gagal build/tidak tersedia untuk 3.15:

```sh
.venv/bin/python -m pip install aiomysql
```

Ganti `asyncmy` menjadi `aiomysql` di manifest runtime, ubah `DATABASE_URL` serta
`TEST_DATABASE_URL` menjadi `mariadb+aiomysql://...`, dan atur URL test Make:

```sh
make test-integration TEST_DATABASE_URL='mariadb+aiomysql://test:test-password@127.0.0.1:3307/starter_test?charset=utf8mb4'
```

Catat error build sebenarnya di bagian ini dan jalankan ulang script pin dengan URL baru.
Kedua driver sudah diizinkan oleh Settings. **Fallback belum diterapkan**; asyncmy sudah lolos
pengujian pada platform di atas. Perubahan driver memerlukan pengujian dan pin ulang.

Versi utama dari pin Python 3.15.2 yang telah diuji; daftar lengkap ada di `requirements*.txt`:

| Paket | Versi teruji (Python 3.15.2) |
|---|---|
| FastAPI | 0.162.2 |
| Uvicorn | 0.54.0 |
| SQLAlchemy / asyncmy | 2.0.44 / 0.2.18 |
| Alembic | 1.20.1 |
| Pydantic | 2.14.3 |
| pydantic-settings | 2.16.2 |
| pytest / pytest-asyncio / pytest-cov | 9.2.0 / 1.4.1.post1 / 7.1.0 |
| httpx | 0.28.1 |
| Ruff / mypy / pre-commit | 0.17.4 / 2.4.1 / 4.7.0 |

## Hasil verifikasi — 8 November 2026 WIB

| Definition of Done | Hasil aktual |
|---|---|
| Instalasi bersih dependency di Python 3.15 | **Lolos**: script pin membuat venv Python 3.15.2 baru dan menulis pin setelah seluruh pemeriksaan lolos |
| Instalasi ulang dari pin tersimpan | **Lolos**: venv 3.15.2 baru, wheel cache lokal, `--no-index --no-deps`; freeze runtime 22 paket dan gabungan 49 paket cocok persis dengan requirements |
| `pip check` | **Lolos**: tidak ada dependency terpasang yang rusak |
| `ruff check .` dan `ruff format --check .` | **Lolos setelah perbaikan**: Ruff 0.17.4, 49 file terformat |
| `mypy app` strict | **Lolos**: mypy 2.4.1, 32 source files |
| Unit test Python 3.15.2 | **Lolos setelah perbaikan**: 128 passed, coverage **90,62%** |
| Regresi keamanan | **Lolos**: penolakan DB non-test sebelum perintah eksternal, isolasi filter pytest, penyamaran secret, batas body/stream/header, CORS dan request ID |
| Seluruh test + coverage ≥85% | **Lolos setelah perbaikan**: 134 passed (128 unit + 6 MariaDB), tanpa skip, coverage **99,63%**, 4,52 detik; dijalankan dari terminal pengguna |
| Upgrade lalu downgrade di MariaDB | **Lolos setelah perbaikan**: `make test-integration` menjalankan upgrade ke `0001` dan downgrade ke `base` pada `starter_test`; SQL offline dan tes urutan perintah juga lolos |
| Compose + request melalui Kong | **Belum terverifikasi live**: Compose app, override remote, dan Compose test tervalidasi; infrastruktur existing belum diuji |
| Tidak ada TODO/debug print/kode mati/secret asli | Pemeriksaan source dilakukan; contoh credential hanya untuk lokal |
| README lengkap | Tersedia: quick start, layer, modul baru, error, auth, kompatibilitas, dan batas verifikasi |

Pemeriksaan ulang: sintaks 45 file Python pada app/migrations/tests lolos dengan parser Python
3.15.2, target Ruff/mypy tetap 3.15, dan `sh -n scripts/lock-dependencies.sh` lolos.
Pemeriksaan sebelumnya: `compileall` untuk app/migrations/tests lolos di Python 3.15.2;
OpenAPI berhasil dibangun dan seluruh target Makefile berhasil diperiksa dengan dry run.

Full suite dan script pin dijalankan melalui terminal pengguna karena akses jaringan/Docker
dari sandbox tertahan mekanisme approval. Output terminal menunjukkan seluruh pemeriksaan lolos
dan pin berhasil ditulis; kedua berkas requirements serta data coverage diperiksa kembali di
workspace. Pengujian memakai `127.0.0.1:3307/starter_test`; database utama dan Kong existing
tidak diubah. Hasil lama Python 3.14 tidak menjadi dasar pin ini.

Instalasi ulang dari pin dilakukan terpisah di sandbox memakai cache wheel yang sudah diunduh.
`pip check` lolos untuk runtime saja maupun runtime + development; import dependency native,
Ruff, dan mypy juga lolos pada venv baru tersebut. `.venv` proyek sudah diselaraskan dengan
seluruh 49 pin. Full suite MariaDB tidak diulang di sandbox karena pembatasan koneksi tetap ada.

Perbaikan keamanan menambah 41 kasus unit test tanpa mengubah pin dependency. Percobaan
`make test-integration` dari sandbox ditolak automatic approval review dengan error
`This model is not supported when using X-OpenAI-Internal-Codex-Responses-Lite`; percobaan itu
tidak dieksekusi. Pengguna kemudian menjalankan perintah tersebut pada versi akhir dari terminal
di luar sandbox: **134 passed**, coverage **99,63%**, upgrade dan downgrade berhasil pada
`starter_test` (2026-11-08). Konfigurasi Kong yang berjalan dan database utama tidak diubah.
