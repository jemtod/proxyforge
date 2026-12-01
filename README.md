# proxyforge

CLI Python untuk mengumpulkan proxy publik gratis dan memeriksa mana yang
merespons. Mendukung HTTP, HTTPS, SOCKS4, dan SOCKS5, dengan menu angka,
dialog pilih file, progress concurrent, serta hasil yang dipisahkan per protokol.
Jalankan langsung dengan `python main.py`; tidak perlu proses packaging.

![Menu utama proxyforge](docs/screenshots/menu.svg)

Gambar dokumentasi merupakan rekaman render komponen Rich dengan **data sintetis**,
bukan klaim jumlah, kecepatan, atau keberhasilan proxy publik. Versi teks tersedia
pada [folder contoh tampilan](docs/screenshots/).

## Instalasi

Butuh Python 3.11 atau lebih baru, akses internet untuk scraping/checking, dan
Tkinter dengan sesi desktop aktif untuk dialog menu 2.

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

Jika perintah `python` belum tersedia, gunakan `python3` sebelum mengaktifkan
virtual environment. Pada Debian/Ubuntu, Tkinter biasanya disediakan oleh
`sudo apt install python3-tk`. Untuk macOS/Windows, gunakan distribusi Python
yang menyertakan Tcl/Tk. Menu lain tetap bisa dibuka jika Tkinter tidak tersedia.

HTTPX menggunakan ekstra `httpx[socks]` untuk SOCKS5. Dukungan SOCKS4 memakai
transport `httpx-socks[asyncio]`. Keduanya sudah ada di `requirements.txt`:

```bash
python -m pip install 'httpx[socks]' 'httpx-socks[asyncio]'
```

Lihat [dokumentasi HTTPX](https://www.python-httpx.org/advanced/proxies/) dan
[httpx-socks](https://github.com/romis2012/httpx-socks) untuk perbedaan transport.

### Perintah `proxyforge`

Dari folder proyek, dengan virtual environment aktif:

```bash
./bin/proxyforge
# Atau tambahkan launcher lokal ke PATH selama sesi shell:
export PATH="$PWD/bin:$PATH"
proxyforge
```

Alternatif lintas platform: `python -m proxyforge`. Launcher bukan instalasi
paket global. File hasil dan `config.json` menggunakan **direktori kerja saat
perintah dijalankan**, jadi jalankan dari folder proyek untuk lokasi konsisten.

## Menu

| Nomor | Fungsi |
| --- | --- |
| 1 | Scrape seluruh sumber aktif, deduplikasi endpoint, lalu simpan `proxy.txt`. |
| 2 | Langsung buka dialog native, baca file terpilih, periksa proxy, lalu simpan yang live ke `live.txt`. |
| 3 | Baca statistik `live.txt` terakhir: jumlah per protokol, waktu tercepat/rata-rata yang tersedia, serta timestamp file. |
| 4 | Ubah timeout, worker concurrent, URL test, dan sumber aktif. Perubahan valid langsung disimpan ke `config.json`. |
| 5 | Keluar dengan panel penutup. |

Navigasi memakai angka dan Enter. Pilih 0 untuk kembali dari submenu pengaturan.
Ctrl+C selama operasi membatalkan pekerjaan dan kembali ke menu; Ctrl+C pada
menu utama atau akhir input (EOF) menutup program. Worker dan client dibersihkan
sebelum operasi berakhir. Tidak ada prompt ketik path sebelum dialog menu 2.

### Menu 1: scraping

![Contoh hasil scraping](docs/screenshots/scrape.svg)

Sumber diambil secara concurrent sesuai batas worker. Tabel per sumber memakai
jumlah record sebelum deduplikasi global. Hasil akhir menggunakan endpoint unik
`ip:port`: kandidat pertama menurut urutan sumber aktif menang, termasuk jika
protokol berbeda. Record yang sama dengan beberapa protokol dapat muncul dalam
hitungan sumber, tetapi hanya satu endpoint disimpan. Hasil scrape selalu
berstatus UNCHECKED; jalankan menu 2 untuk memeriksanya.

Jika sebagian sumber gagal, hasil sumber yang berhasil tetap disimpan dan error
ditampilkan. Jika seluruh sumber gagal atau tidak ada sumber aktif, file lama
dipertahankan. Daftar kosong yang valid dari sumber berhasil tetap menulis hasil
kosong. Tidak ada retry otomatis atau upaya melewati blokir sumber.

### Menu 2: checker

![Contoh hasil checker](docs/screenshots/checker.svg)

Pilih `proxy.txt` hasil scrape atau file UTF-8 milik sendiri pada dialog. Jika
pemilihan dibatalkan, program kembali ke menu utama tanpa mengubah hasil lama.
Dialog membutuhkan sesi desktop dengan display aktif; pada SSH/headless,
program menampilkan error yang menjelaskan keterbatasan tersebut. Tidak ada
fallback ketik path manual.

Proxy tanpa protokol dicoba berurutan **HTTP → HTTPS → SOCKS5 → SOCKS4**.
Proxy dengan protokol eksplisit atau header bagian hanya dicoba sesuai jenisnya.
Status HTTP 2xx pertama dicatat sebagai LIVE; redirect, 407, error HTTP, dan
kegagalan jaringan dianggap gagal. Bila semua percobaan gagal, hasilnya DEAD.

HTTPS berarti TLS pada koneksi ke server proxy, bukan sekadar HTTP CONNECT
menuju situs HTTPS. Kolom `Https: Yes` pada tabel lama Free Proxy List tidak
dianggap bukti TLS pada koneksi proxy; protokol eksplisit dari sumber diutamakan.

Timeout berlaku untuk keseluruhan **setiap percobaan protokol**. Input tanpa
protokol dapat membutuhkan sekitar empat kali timeout ditambah overhead cleanup.
Waktu respons memakai clock monotonik dari pembuatan client sampai header
respons diterima. Body tidak diunduh, jadi nilai ini bukan kecepatan transfer
atau bukti integritas respons. Verifikasi TLS tetap aktif; checker tidak memakai
proxy environment dan tidak melakukan fallback ke koneksi langsung.

Progress menampilkan spinner, persentase, estimasi waktu, jumlah kandidat aktif,
serta maksimal lima hasil terbaru dan tiga kandidat aktif. Warna protokol:
HTTP cyan, HTTPS hijau, SOCKS4 kuning, SOCKS5 magenta. Simbol dan teks LIVE/DEAD
mendampingi warna. Ringkasan menghitung kandidat live dari seluruh kandidat yang
diperiksa; jumlah endpoint unik yang disimpan bisa lebih kecil.

Input kosong/tanpa proxy valid mempertahankan `live.txt` lama. Jika checking
selesai tetapi semua proxy dead, `live.txt` sengaja diganti hasil kosong.
Baris invalid dan duplikasi dilaporkan; proxy valid lain tetap diperiksa.

### Menu 3: statistik

![Contoh statistik](docs/screenshots/stats.svg)

Statistik dibaca dari `live.txt`, sehingga tersedia setelah program dibuka ulang
serta tidak memicu pengecekan jaringan. File lama tanpa metadata waktu memakai
`-` pada kolom waktu. Timestamp berasal dari modifikasi file, bukan catatan
pemeriksaan independen; menyalin atau menyunting file dapat mengubahnya.
Hasil tersimpan perlu dicek ulang untuk mengetahui kondisi sekarang.

### Menu 4 dan 5: pengaturan serta keluar

![Contoh pengaturan](docs/screenshots/settings.svg)

![Contoh pemilihan sumber](docs/screenshots/sources.svg)

![Contoh panel keluar](docs/screenshots/exit.svg)

Jika `config.json` tidak ada, program memakai default tanpa menulis file.
Pengaturan invalid ditolak. JSON rusak saat startup menghasilkan pesan error
dan exit code 1 tanpa menimpa file. Contoh konfigurasi valid:

```json
{
  "timeout": 10.0,
  "concurrency": 50,
  "test_url": "https://httpbin.org/ip",
  "active_sources": ["source_a", "source_b", "thespeedx", "monosans", "proxifly", "vakhov"]
}
```

Timeout harus lebih dari 0 hingga 300 detik; worker 1 hingga 1000; URL test
HTTP/HTTPS tanpa kredensial atau spasi. Semua enam sumber aktif pada konfigurasi
baru. **Konfigurasi lama mempertahankan pilihan sumbernya**: aktifkan sumber baru
melalui menu 4 → 4. Daftar sumber kosong berarti semua dinonaktifkan.

## Sumber publik

| ID konfigurasi | Sumber resmi | Format yang dipakai |
| --- | --- | --- |
| `source_a` | [Geonode](https://geonode.com/free-proxy-list) | API JSON, satu halaman dengan limit 500 record. |
| `source_b` | [Free Proxy List](https://free-proxy-list.net/) | Tabel HTML dengan header kolom, termasuk format lama. |
| `thespeedx` | [TheSpeedX/PROXY-List](https://github.com/TheSpeedX/PROXY-List) | File `http.txt`, khusus HTTP. |
| `monosans` | [monosans/proxy-list](https://github.com/monosans/proxy-list) | `proxies/all.txt` dengan awalan protokol. |
| `proxifly` | [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) | `proxies/all/data.txt` dengan awalan protokol. |
| `vakhov` | [vakhov/fresh-proxy-list](https://github.com/vakhov/fresh-proxy-list) | File `http.txt`, khusus HTTP. |

URL pengambilan ada pada kelas scraper di `proxyforge/scrapers/`. Jumlah,
protokol yang tersedia, struktur, serta akses sumber dapat berubah kapan saja.
Sumber mungkin memiliki isi yang saling tumpang tindih. Jumlah sumber tambahan
tidak menjamin seluruh endpoint baru atau lebih banyak proxy yang live.
Scraper teks menolak respons nonkosong yang tidak memiliki proxy valid agar
halaman error HTTP 200 tidak dianggap hasil kosong yang berhasil.

## Format file

Input menerima `ip:port` atau `protocol://ip:port`, termasuk UTF-8 BOM dan newline
Windows. IPv6 wajib memakai kurung siku, misalnya `socks5://[2001:db8::1]:1080`.
Hostname, autentikasi proxy, path, query, dan komentar inline setelah alamat belum
didukung. Baris kosong dan komentar berawalan `#` diabaikan.

Contoh `proxy.txt` (alamat dokumentasi, bukan proxy sungguhan):

```text
===== HTTP =====

192.0.2.1:8080
192.0.2.2:3128

===== SOCKS5 =====

192.0.2.3:1080
```

Header bagian berlaku untuk baris berikutnya; awalan protokol pada baris selalu
diutamakan. Tanpa header/awalan, protokol `None` akan dideteksi checker.
`===== UNKNOWN =====` mengembalikan protokol ke `None`. Header tidak dikenal
dilaporkan dan baris tanpa skema di bawahnya ditolak sampai header valid berikutnya.

Contoh `live.txt` dengan waktu sintetis:

```text
===== HTTP =====

# response_time_ms: 125.5
192.0.2.1:8080

===== SOCKS5 =====

# response_time_ms: 80.25
192.0.2.3:1080
```

Metadata komentar disimpan di atas alamat agar baris proxy tetap berupa `ip:port`.
Pembaca memulihkan waktu, tetapi semua input tetap UNCHECKED. Metadata rusak
dilaporkan tanpa membuang proxy valid berikutnya. Komentar waktu berlaku untuk
alamat berikutnya; header, komentar biasa, atau baris invalid memutus kaitannya.

`read_proxy_file(path)` mengembalikan `ReadResult(proxies, issues, duplicate_count)`.
Duplikasi pembacaan memakai alamat/port/protokol, sehingga protokol eksplisit
berbeda tetap bisa diperiksa. `write_proxy_file(proxies, path="proxy.txt")` dan
`write_live_file(results, path="live.txt")` mengembalikan jumlah endpoint unik
tersimpan. Penyaringan LIVE dilakukan sebelum deduplikasi; LIVE tanpa protokol
ditolak. Bagian kosong tidak ditulis. Ekspor kosong berisi `# Tidak ada proxy.`.

Penulisan hasil memakai file sementara pada direktori tujuan dan penggantian
atomik. Error sebelum penggantian mempertahankan file lama. Direktori tujuan
harus sudah ada. Error file/encoding diteruskan oleh layer I/O dan ditampilkan UI.

## Pengembangan dan pengujian

```bash
python -m pytest -q -rs
python -m compileall -q main.py proxyforge tests scripts
```

Test memakai `httpx.MockTransport`, file sementara, clock tiruan, dan Tkinter
tiruan. Tidak memakai proxy publik. Pembuatan Tk root nyata hanya diuji jika
Tkinter/display tersedia, lalu dilewati dengan alasan yang jelas pada headless.
Tidak perlu `pytest-asyncio` karena test async dijalankan melalui `asyncio.run()`.

Workflow [CI](.github/workflows/ci.yml) berjalan pada push, pull request, atau
pemicu manual dengan matriks Python 3.11 dan 3.12. Workflow memasang requirements,
menjalankan pytest dalam mode headless, dan memeriksa entry point dengan EOF.
Menambahkan workflow tidak otomatis menjalankan GitHub Actions sebelum proyek
berada pada repositori GitHub.

Struktur utama:

```text
main.py
bin/proxyforge
proxyforge/
  config.py
  checker/live_checker.py
  core/        # model, worker pool, deduplikasi, orkestrasi scraping
  io/          # pembaca/penulis file
  scrapers/    # kontrak, parser sumber, registry
  ui/          # banner, menu/progress Rich, dialog native
scripts/render_examples.py
tests/fixtures/
docs/screenshots/
.github/workflows/ci.yml
```

Core tidak mengimpor Rich atau Tkinter. `LiveChecker.check_many()` menyediakan
callback async `on_start(index, proxy)` dan `on_result(index, result)` untuk UI.
`run_pool()` membuat task sebanyak worker yang diperlukan; urutan hasil mengikuti
input. Kegagalan callback/program membatalkan dan menunggu worker lainnya.
Client dan transport dimiliki setiap percobaan checker, sementara scraper
memakai client bersama yang dimiliki pemanggil.

### Menambah sumber

Untuk sumber teks berprotokol tetap, turunkan `TextListScraper`. Contoh berikut
menunjukkan integrasi file SOCKS4 TheSpeedX sebagai sumber terpisah:

```python
from proxyforge.core.models import Protocol
from proxyforge.scrapers.text_sources import TextListScraper

class TheSpeedXSocks4Scraper(TextListScraper):
    source_id = "thespeedx_socks4"
    name = "TheSpeedX (SOCKS4)"
    url = "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt"
    default_protocol = Protocol.SOCKS4
```

Daftarkan kelas pada `SCRAPERS` di `scrapers/registry.py`, lalu aktifkan melalui
menu sumber. Tambahkan ID ke `DEFAULT_SOURCES` jika diinginkan untuk konfigurasi
baru. Untuk JSON/HTML, turunkan `BaseScraper` dan implementasikan `parse(response)`
yang mengembalikan `list[Proxy]`. `fetch()` bawaan menangani request dan error
HTTP, sedangkan `ScraperError` mengisolasi kegagalan sumber dari sumber lain.
Tambahkan test MockTransport untuk data valid, data rusak, kosong, dan HTTP gagal.

### Menghasilkan ulang contoh tampilan

```bash
python scripts/render_examples.py
```

Script memakai komponen UI yang sama dan data sintetis beralamat dokumentasi.
Output berupa SVG mandiri serta teks per menu di `docs/screenshots/`, tanpa
request jaringan, GUI, atau perubahan pada `proxy.txt`, `live.txt`, dan konfigurasi
pengguna. SVG adalah rekaman render terminal, bukan screenshot dialog desktop.
Buka SVG di browser atau baca file `.txt` jika tampilan gambar tidak tersedia.

## Etika dan keterbatasan

Gunakan hanya untuk tujuan yang diizinkan dan patuhi ketentuan sumber serta
situs tujuan. Proxy publik gratis tidak stabil, dapat mencatat atau mengubah
lalu lintas, dan tidak menjamin anonimitas. Jangan kirim kata sandi, token,
data pribadi, atau informasi sensitif melalui proxy yang tidak dipercaya.
Hasil LIVE hanya berarti URL test memberi respons sukses pada saat pengecekan.
Pengguna bertanggung jawab atas penggunaan tool dan proxy yang dipilih.

Jangan menaikkan worker tanpa mempertimbangkan koneksi lokal dan beban layanan.
Hasil scraping adalah snapshot, bukan seluruh database penyedia. Tidak ada
pengukuran exit IP, tingkat anonimitas, autentikasi proxy, atau pengujian isi
respons pada implementasi ini.

## Roadmap

- Pagination Geonode dengan batas jumlah halaman dan jeda permintaan.
- Statistik riwayat pemeriksaan dengan waktu pemeriksaan terpisah dari mtime file.
- Input file lewat argumen CLI untuk penggunaan headless tanpa mengganti dialog default.
- Autentikasi proxy dan verifikasi exit IP opsional.
- Pengujian lintas OS serta panduan distribusi paket jika diperlukan.

## Lisensi

Kode proyek memakai [MIT License](LICENSE). Daftar proxy diunduh dari sumber
pihak ketiga saat program berjalan; atribusi sumber ada pada tabel di atas.
Lisensi proyek tidak mengubah lisensi atau ketentuan data pihak ketiga.
