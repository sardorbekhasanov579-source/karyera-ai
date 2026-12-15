TENGIMKONAI — o'rnatish va ishga tushirish
=========================================

Kerak: Python 3.10 yoki yangiroq (python.org). Sayt uchun boshqa kutubxona kerak emas.
Navoiy ovozi uchun: NVIDIA (CUDA) videokarta va o'rnatilgan CosyVoice + navoiy-tts.

1. ZIP ni oching. start.bat ni ikki marta bosing. config.env ochiladi.
2. config.env ichiga yozing:
     GEMINI_API_KEY       — aistudio.google.com dan olingan kalit
     COSYVOICE_DIR        — CosyVoice papkasi
     COSYVOICE_MODEL_DIR  — CosyVoice2-0.5B papkasi
     NAVOIY_DIR           — navoiy-tts papkasi (emotion_600h_joint.pt shu yerda)
     VOICE_REFERENCE      — ruxsat olingan odam ovozining qisqa WAV yozuvi
     TTS_PYTHON           — Navoiy o'rnatilgan muhitdagi python.exe
3. start.bat ni qayta ishga tushiring. Ovoz oynasida "Navoiy TTS tayyor" chiqishini kuting.
4. Brauzerda: http://localhost:8000

Moderator yaratish (e'lonlarni tasdiqlash uchun, shu papkada cmd oching):
     python app.py admin siz@pochta.uz
Namoyish uchun namunaviy e'lonlar (ixtiyoriy):
     python app.py demo
Parolni tiklash:
     python app.py reset foydalanuvchi@pochta.uz

Ishlash tartibi
  Ish beruvchi ro'yxatdan o'tadi -> e'lon qo'shadi -> moderator tasdiqlaydi
  -> ish izlovchi AI yordamida CV yaratadi va saqlaydi; alohida rozilik bersa nomzodlar katalogiga chiqadi va ariza yuboradi -> ish beruvchi holatini o'zgartiradi.

Navoiy boshqacha o'rnatilgan bo'lsa (masalan WSL yoki OpenAI-uslubidagi server):
  TTS_URL ga o'sha server manzilini, TTS_API=openai ni yozing va TTS_PYTHON ni bo'sh qoldiring.
  Navoiy mualliflari Windows uchun ko'rsatma bermagan; Windowsda o'rnatish ishlamasa WSL2 sinang.

Internetga chiqarishdan oldin
  Hozirgi holat bitta kompyuter yoki namoyish uchun. Ommaviy ishga tushirishda HTTPS (reverse proxy),
  SECURE_COOKIE=1, ma'lumotlar bazasining zaxira nusxasi, email tasdiqlash va shaxsiy ma'lumotlarga
  oid qonun talablari (O'zbekistonda saqlash, rozilik) kerak.
  Proxy orqasida so'rov limitlari barcha foydalanuvchilar uchun umumiy bo'lib qoladi.

config.env va data papkasini hech kimga bermang, GitHub ga yuklamang.
