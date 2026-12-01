# Arah tampilan terminal

CLI untuk pengguna terminal yang mengumpulkan dan memeriksa proxy publik.
ENERGY 2 / RHYTHM 1 / MOTION 2 untuk CLI tahap 5.

- ASCII PROXYFORGE menjadi fokus dan identitas sesuai brief pengguna.
- Aksen cyan menandai judul; teks biasa mengikuti warna terminal pengguna.
- Font monospace bawaan terminal menjaga bentuk ASCII dan alamat proxy.
- Panel membatasi menu agar navigasi angka mudah dipindai.
- Satu baris kosong memisahkan judul, status, dan konfigurasi.
- Terminal sempit memakai judul satu baris supaya ASCII tidak terpotong.
- Spinner dan progress hanya bergerak selama operasi untuk menandai pekerjaan aktif.
- Satu area Live memuat progress serta hasil terbaru agar output tidak saling menimpa.
- Warna protokol mengikuti brief: cyan HTTP, hijau HTTPS, kuning SOCKS4, magenta SOCKS5.
- Simbol serta teks LIVE/DEAD mendampingi warna agar maknanya tidak bergantung pada warna.
- Ikon globe, petir, grafik, roda gigi, dan pintu mengikuti menu yang diminta pengguna.
- Tabel memuat maksimal lima hasil terbaru dan tiga proxy aktif agar tetap terbaca.
- Tema dasar mengikuti terminal, tanpa mengubah warna latar atau font pengguna.
- Ctrl+C membatalkan operasi; progress berhenti saat operasi selesai atau gagal.
