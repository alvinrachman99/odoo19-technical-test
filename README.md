# Odoo 19 — Technical Test Odoo Developer (Mid Level)

Jawaban soal **B. Mid Level**:

| Soal | Modul | Isi |
|------|-------|-----|
| B.a Buat reporting | [`addons/sale_purchase_report`](addons/sale_purchase_report) | Wizard periode → Excel per produk: qty beli/jual & rata-rata harga beli/jual |
| B.b Buat API | [`addons/attendance_api`](addons/attendance_api) | Model attendance + REST API `GET`/`POST /api/attendance` dengan autentikasi API key |

Dibuat dan diuji pada image resmi `odoo:19` (19.0) + `postgres:16`, tanpa dependensi Python tambahan
(`xlsxwriter` sudah ada di image).

```
.
├── docker-compose.yml
├── .env.example
├── addons/
│   ├── attendance_api/          # B.b
│   └── sale_purchase_report/    # B.a
└── postman/
    └── attendance_api.postman_collection.json
```

## 1. Instalasi (Docker Compose)

```bash
cp .env.example .env            # opsional: ubah port / kredensial DB
docker compose up -d db

# Buat database "test" DENGAN demo data, lalu install Sales, Purchase, dan kedua modul.
# Catatan: sejak Odoo 19 demo data tidak lagi dimuat secara default -> wajib --with-demo.
docker compose run --rm odoo -- -d test \
  -i sale_management,purchase,attendance_api,sale_purchase_report \
  --with-demo --stop-after-init

docker compose up -d odoo
```

Buka http://localhost:8070 dan login `admin` / `admin` (user demo bawaan).

- Port Odoo `8070` (atur lewat `ODOO_PORT`). Port Postgres tidak di-expose ke host.
- Odoo dijalankan dengan `--db-filter=^test$`. Route API memakai `auth='none'`, jadi database harus
  bisa ditentukan tanpa session. Kalau nama DB-nya lain, set `ODOO_DB` di `.env`.
- Untuk update modul setelah ada perubahan kode:
  `docker compose run --rm odoo -- -d test -u attendance_api,sale_purchase_report --stop-after-init && docker compose restart odoo`

## 2. B.a — Sale & Purchase Report (`sale_purchase_report`)

Menu: **Sales → Reporting → Sale & Purchase Report** (grup *Sales / Administrator*).

1. Isi **Start Date** dan **End Date** (default: awal bulan ini s/d hari ini). Jika start > end,
   muncul `ValidationError`.
2. Klik **Generate Excel**, file `sale_purchase_report_<start>_<end>.xlsx` akan terunduh.

Kolom Excel: `No.`, `Nama Produk`, `Total Quantity Pembelian`, `Total Quantity Penjualan`,
`Rata-Rata Harga Pembelian`, `Rata-Rata Harga Penjualan`.

Aturan pengambilan data:

| | Penjualan | Pembelian |
|---|---|---|
| Sumber | `sale.order.line` | `purchase.order.line` |
| Status order | `sale` (Sales Order) | `purchase` (Purchase Order) |
| Filter tanggal | `order_id.date_order` di dalam periode | `order_id.date_order` di dalam periode |
| Qty | `product_uom_qty` → dikonversi ke UoM produk | `product_qty` → dikonversi ke UoM produk |
| Nilai | `price_subtotal` (tanpa pajak, setelah diskon) | `price_subtotal` |

- Baris section/note (`display_type`) dan down payment tidak ikut dihitung.
- Produk yang hanya muncul di salah satu sisi tetap ditampilkan, sisi lainnya bernilai 0.
- Agregasi memakai `_read_group` (SQL `GROUP BY`) yang dikelompokkan per produk, UoM baris, mata uang, dan
  company, sehingga konversi UoM dan mata uang dilakukan per kelompok, bukan per baris.

## 3. B.b — Attendance API (`attendance_api`)

Model `attendance.record`: `nama` (Char), `tanggal` (Datetime, disimpan UTC), `tipe`
(Selection `check_in` / `check_out`), `longitude` & `latitude` (Float). Menu **Attendance API →
Attendance** berisi list, form, dan search view (filter tipe/tanggal, group by).

### 3.1 Membuat API key

1. Login ke Odoo, klik avatar (pojok kanan atas) → **My Preferences** → tab **Account Security**.
2. Klik **New API Key**, isi password, beri nama (mis. `attendance-app`), pilih durasi, lalu **Generate Key**.
3. Salin key-nya. Key hanya ditampilkan sekali, dan yang tersimpan di DB hanya hash-nya.

User yang dipakai harus *Internal User*. API berjalan atas nama pemilik key, sehingga access rights,
`create_uid`, dan log mengikuti user tersebut. Pada Odoo 19, key milik user non-admin wajib punya masa
berlaku (default maksimal 1 hari, bisa diatur per grup), sedangkan admin boleh tanpa batas.

### 3.2 Endpoint

Semua request wajib menyertakan header `Authorization: Bearer <API_KEY>`.
Response selalu berupa JSON `{"code", "message"[, "data"]}`, dan HTTP status sama dengan `code`.

**GET `/api/attendance?start_date=&end_date=`**

```bash
export API_KEY=...   # key dari langkah 3.1
curl -s "http://localhost:8070/api/attendance?start_date=2026-12-01&end_date=2026-12-31" \
  -H "Authorization: Bearer $API_KEY"
```
```json
{
  "code": 200,
  "message": "Success",
  "data": [
    {"nama": "Budi", "tanggal": "2026-12-01T01:00:00Z", "tipe": "check_in",
     "longitude": 106.8272, "latitude": -6.1751}
  ]
}
```

- Kedua parameter bersifat opsional. Tanpa filter, semua data dikembalikan dan diurutkan berdasarkan `tanggal`.
- Format yang diterima: `YYYY-MM-DD`, `YYYY-MM-DD HH:MM:SS`, atau ISO 8601 (`2026-12-01T08:00:00+07:00`, `...Z`).
  Nilai tanpa offset dianggap **UTC**.
- `end_date` yang hanya berisi tanggal bersifat inklusif sampai akhir hari tersebut (UTC).

**POST `/api/attendance`**

```bash
curl -s -X POST "http://localhost:8070/api/attendance" \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"nama": "Budi", "tanggal": "2026-12-01 08:00:00+07:00", "tipe": "check_in",
       "longitude": 106.8272, "latitude": -6.1751}'
```
```json
{"code": 200, "message": "Success"}
```

- Kelima field wajib diisi. Field yang tidak dikenal ditolak.
- `tipe` menerima `check_in` / `check_out` (label `Check In` / `Check Out` juga diterima).
- `longitude` di rentang −180..180 dan `latitude` di rentang −90..90 (angka atau string angka).
- `tanggal` dengan offset dikonversi lalu disimpan dalam UTC. Contoh di atas tersimpan sebagai `2026-12-01 01:00:00`.

### 3.3 Kode error

| HTTP / `code` | Kapan |
|---|---|
| 400 | Format tanggal salah, `start_date` > `end_date`, JSON rusak/bukan object, `Content-Type` bukan JSON, field kurang/tak dikenal, `tipe` salah, koordinat bukan angka / di luar rentang |
| 401 | Header `Authorization` tidak ada atau bukan Bearer, key salah/kadaluarsa/dicabut, user nonaktif, atau scope key tidak cocok |
| 403 | Key valid, tetapi pemiliknya tidak punya akses ke model (mis. user portal) |

Contoh:
```bash
curl -s http://localhost:8070/api/attendance
# {"code": 401, "message": "Missing or malformed Authorization header, expected 'Bearer <api key>'"}
curl -s http://localhost:8070/api/attendance -H "Authorization: Bearer salah"
# {"code": 401, "message": "Invalid or expired API key"}
curl -s "http://localhost:8070/api/attendance?start_date=01-12-2026" -H "Authorization: Bearer $API_KEY"
# {"code": 400, "message": "Invalid datetime for 'start_date': '01-12-2026'. Expected YYYY-MM-DD, ..."}
```

### 3.4 Postman

Import `postman/attendance_api.postman_collection.json`, lalu isi variabel collection `api_key` (dan `base_url`
bila port-nya berbeda). Collection berisi 13 request (4 sukses, 9 error), masing-masing dengan test
status code.

## 4. Asumsi & keputusan desain

**Rata-rata harga = weighted average** (`Σ subtotal / Σ qty`), bukan rata-rata sederhana dari `price_unit` per baris.
- Contoh: beli 100 unit @10 dan 1 unit @100. Rata-rata sederhana menghasilkan 55, padahal harga per unit
  yang sebenarnya dibayar adalah 1.100 / 101 ≈ 10,89. Weighted average mencerminkan harga per unit
  riil sehingga bisa dibandingkan langsung dengan harga jual untuk melihat margin.
- `price_subtotal` dipakai karena sudah memperhitungkan diskon dan tidak termasuk pajak, sehingga harga
  beli dan jual sebanding.
- Karena qty sudah dikonversi ke UoM produk, rata-ratanya adalah harga per UoM produk. Contoh dari data
  demo: Office Chair Black dibeli 10 *Dozens* senilai 2.505, sehingga tercatat 120 *Units* dengan rata-rata 20,875.

**Status order.** Di Odoo 19 state `done` sudah dihapus dari SO dan PO. Order yang dikunci tetap berstatus
`sale` / `purchase` dengan flag `locked`. Karena itu filter yang dipakai `state = 'sale'` dan
`state = 'purchase'`, sedangkan draft/RFQ/sent/to approve/cancel tidak dihitung.

**Tanggal report.** Start/End Date adalah tanggal di timezone user, lalu dikonversi ke rentang UTC
`[start 00:00, end+1 00:00)` untuk memfilter `date_order`, sama seperti filter tanggal di UI Odoo.

**Mata uang & company.** Subtotal dikonversi ke mata uang company aktif memakai kurs pada End Date. Data
dibatasi pada company yang sedang dipilih (`env.companies`). Pembacaan baris memakai `sudo()` (dengan filter
company eksplisit) karena report ini lintas Sales dan Purchase, sementara aksesnya dibatasi untuk grup
*Sales / Administrator*.

**Autentikasi API memakai API key bawaan Odoo (`res.users.apikeys`)** melalui header `Authorization: Bearer`.
- Tidak perlu membangun mekanisme token sendiri. Key disimpan sebagai hash (passlib), bisa diberi masa berlaku,
  bisa dicabut kapan saja dari Preferences, dan terikat ke user sehingga access rights serta audit trail
  (`create_uid`) tetap berlaku.
- Stateless: tidak ada cookie atau session, dan `save_session=False`, sehingga cocok untuk aplikasi lain.
  Mengirim username/password di setiap request (Basic auth) kurang aman, dan JWT custom berarti
  menambah dependensi serta harus mengelola rotasi secret sendiri.
- Validasi memakai `res.users.apikeys._check_credentials()`, fungsi yang sama dengan yang dipakai Odoo
  untuk XML-RPC dan `auth='bearer'`. Fungsi ini memeriksa hash, masa berlaku, dan status aktif user.
- Scope: key global (dibuat dari UI) diterima. Key juga bisa dibatasi khusus API ini dengan scope
  `attendance_api`, dan key seperti itu tidak bisa dipakai untuk XML-RPC.
- Odoo 19 sebenarnya menyediakan `auth='bearer'`, tetapi saat gagal ia mengembalikan halaman 401 HTML
  dari werkzeug. Route dibuat `type='http'`, `auth='none'`, `csrf=False` dengan validasi manual agar setiap
  error tetap berupa JSON `{code, message}` sesuai kontrak di soal. `type='json'` tidak dipakai karena
  akan membungkus body dan response dalam format JSON-RPC.
- Di produksi, API ini wajib dilayani lewat HTTPS (reverse proxy) agar key tidak terkirim dalam plaintext.

**Lain-lain**
- POST mengembalikan HTTP 200 (bukan 201) sesuai contoh response di soal. Pembuatan record dibungkus
  savepoint agar error validasi tidak meninggalkan record setengah jadi.
- Format `tanggal` di response adalah ISO 8601 UTC (`2026-12-01T01:00:00Z`) agar tidak ambigu bagi aplikasi lain.
- GET belum memakai paginasi karena soal tidak memintanya. Ini bisa ditambahkan dengan `limit`/`offset` bila data besar.
