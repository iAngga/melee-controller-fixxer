# Melee Tuner: isi project dan arah pengembangan

_Kondisi per 16 Desember 2026._

Melee Tuner membuat controller XInput biasa (dites di 8BitDo Ultimate 2C) lebih nyaman dan konsisten untuk Melee di Slippi.

```
controller asli → engine (filter, gate, notch, remap) → controller Xbox virtual → Dolphin
```

Engine jalan di proses terpisah, jadi tampilan aplikasi tidak memperlambat input.

## Yang sudah ada

| Area | Fitur |
|---|---|
| **Stick** | Filter snapback, deadzone, bentuk gate, notch (wavedash max/min, shield drop, firefox, custom) |
| **Kalibrasi** | Wizard awal, kalibrasi center dan putaran stick, tuner snapback otomatis |
| **Tombol** | Remap, macro, titik tekan shield, hotkey dari controller |
| **Profil** | Profil per karakter, share lewat file atau kode |
| **Latihan** | Trainer 4 drill dengan riwayat harian, analisis replay Slippi |
| **Dolphin** | Setel config otomatis dengan backup, auto sync slot XInput |
| **Streaming** | Input display OBS, overlay di atas game |
| **Sistem** | Tes latency, cek aturan turnamen, log dan export, undo, mode Beginner/Advanced, autostart |

Susunan folder dan cara menjalankan ada di [README](../README.md).

## Kondisi dari log terakhir

- **Reconnect otomatis berhasil** di pemakaian asli, tanggal 14 dan 16 Desember.
- **Snapback:** leak yang tercatat 77–99 ms setelah stick dilepas cocok dengan gerakan balik arah yang disengaja, bukan pantulan pegas. Detektor lama menghitungnya sebagai leak; sekarang dinilai dari bentuk gerakannya. Perlu dikonfirmasi di log pemakaian berikutnya.
- **Wizard** pernah menyetel filter terlalu lemah (10 ms / 30 ms). Sekarang hasilnya tidak bisa di bawah 55 ms / 100 ms.
- **Trainer:** hanya menghitung setelah **Start practice** ditekan. Riwayat lama diarsipkan di `data/trainer_history.before-2026-12-16.json`.
- **Cardinal snap sekarang 8°**, di atas batas sekitar 4,3° di draft aturan turnamen. Turunkan kalau mau ikut turnamen.
- **Analisis replay belum terpakai**, karena folder replay Slippi belum ketemu saat terakhir dicek.

## Yang bisa dikembangkan

### 1. Rapikan dulu (prioritas)

- [x] Setel filter untuk snapback yang lolos di 83–99 ms.
- [x] Periksa dan perbaiki hitungan trainer, supaya hanya menghitung saat sedang latihan.
- [x] Pasang Git, karena project ini belum punya riwayat versi.
- [x] Bersihkan file versi lama yang tersalin ke folder utama, misalnya `engine.py` dan `melee_controller_gui.py`.

### 2. Kembangkan fitur yang sudah ada

- [ ] **Replay → saran setting:** misalnya sudut wavedash meleset, lalu aplikasi menyarankan notch yang cocok.
- [ ] **Trainer:** target harian, latihan per karakter, drill baru seperti ledgedash dan L-cancel.
- [ ] **Profil:** ganti otomatis mengikuti karakter yang dipakai di game.
- [ ] **Snapback tuner:** belajar dari log dan menyarankan perubahan sendiri.
- [ ] **Mode turnamen:** satu tombol untuk mematikan semua yang berisiko dilarang.

### 3. Fitur baru

- [ ] Pemantau kesehatan stick (drift dan keausan dari waktu ke waktu).
- [ ] Rekam dan putar ulang input untuk latihan.
- [ ] Dukungan dua controller.
- [ ] Installer untuk dibagikan ke pemain lain. Perlu dites dulu di controller selain 8BitDo.

## Urutan yang disarankan

**Rapikan dulu → replay ke saran setting → profil otomatis.** Data snapback dan trainer harus benar dulu, karena saran otomatis nanti bergantung pada data itu.
