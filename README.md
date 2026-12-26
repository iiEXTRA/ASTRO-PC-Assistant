<div align="center">
<img src="astro_ai/ui/assets/logo.svg" width="96" alt="">

# ASTRO PC Assistant

**تكلّم، والكمبيوتر ينفّذ.**
A voice assistant for Windows that controls your apps, sound, Discord and PC lighting, in Arabic or English.
</div>

---

<div dir="rtl">

## وش يسوي؟

تضغط الاختصار وتتكلم عادي:

- «شغل آخر مقطع لفلان» · «شغل آخر مقطع شفته» · «شغل آخر أغنية سمعتها» (يقراها من سجل المتصفح على جهازك)
- «شغل قائمة بودكاست فنجان» · «كمل آخر قائمة تشغيل» · «شغل قائمتي الدراسة» (أي قائمة محفوظة في حسابك) · «شغل المشاهدة لاحقًا» · «شغل ميكس طلال مداح»
- «حوّل الإضاءة أبيض مع أزرق» · «خل المراوح تتنفس» · «حط ثيم كوزي»
- «افتح ديسكورد ووطّ الصوت شوي» · «شغّل لي طلال مداح»
- «ادخل روم القيمنق» · «شارك شاشتي» · «ميوت»
- «انقل ديسكورد للشاشة الثانية» · «حط هذا البرنامج في الشاشة اليمين»
- «شغل وضع المونتاج»: من صفحة **الأوضاع** تسحب برامجك على رسمة شاشاتك وتسمي الوضع، وأسترو يفتحها ويرتبها كلها بجملة وحدة
- «حط الكروم يسار» · «فعّل الوضع الداكن» · «كم الساعة؟»

الأوامر البسيطة تتنفذ على جهازك مباشرة. الأوامر اللي تحتاج فهم أكثر تروح لـ Gemini.

## التثبيت

1. نزّل ملف `ASTRO-AI-Setup` من صفحة **Releases** وشغّله.
2. إذا طلعت لك رسالة زرقاء من ويندوز («Windows protected your PC»)، فهذا لأن البرنامج جديد وما عليه توقيع مدفوع. تأكد إنك منزّله من هالصفحة، ثم اضغط **More info** وبعدها **Run anyway**.
3. أول ما يفتح يطلب منك مفتاح Gemini المجاني، وفيه زر يوديك لصفحته.
4. ينزّل نموذج الصوت مرة وحدة: حوالي 0.5 قيقا، ومع كرت NVIDIA ينزّل بعدها 2.2 قيقا زيادة عشان يصير أدق وأسرع.
5. للإضاءة: افتح صفحة **الإضاءة** واضغط **نزّل وجهّز**. ويندوز يطلب موافقتك مرة وحدة.

**يحتاج:** ويندوز 10 أو 11 (64 بت) وإنترنت ومايك. كرت NVIDIA مو شرط.

## الإضاءة: وش يدعم؟

أسترو يستخدم [OpenRGB](https://openrgb.org) المجاني، ويدعم مئات القطع من أغلب الشركات: مذربورد، رام، كرت شاشة، كيبورد، ماوس، ستربات ومبرّدات. ومراوح Lian Li SL Infinity يتحكم فيها أسترو مباشرة. أول ما تفتحه يسألك عن نوع مراوحك (إضاءة داخلية وخارجية، داخلية بس، خارجية بس)، والثيمات والأوامر الصوتية تتأقلم معه.

- **مو كل قطعة في العالم مدعومة.** شوف [قائمة الأجهزة](https://openrgb.org/devices.html) قبل.
- برامج الإضاءة الثانية (iCUE وArmoury Crate وغيرها) ممكن تتعارض معه، فسكّرها.
- أي جهاز ما تبي أسترو يلمسه، طفّه من تبويب «باقي الأجهزة».
- أسترو يغيّر الإضاءة بس، وما يلمس سرعة المراوح.

## التحديثات

أسترو يبحث عن نسخة جديدة إذا اشتغل، وما يثبت شي إلا إذا ضغطت **حدّث الحين** من الإعدادات.

</div>

---

## English

### Install

1. Download `ASTRO-AI-Setup` from **Releases** and run it (no admin rights needed).
2. The installer is not code-signed, so SmartScreen may warn you. Check that you got it from this page, then choose *More info → Run anyway*. `SHA256SUMS.txt` is published with every release.
3. Paste a free [Gemini API key](https://aistudio.google.com/apikey) when asked. It is stored encrypted with Windows DPAPI.
4. The speech model is downloaded once: about 0.5 GB, plus 2.2 GB on PCs with an NVIDIA GPU.
5. For lighting, open the **Lighting** page and press **Download and set up**. Windows asks for approval once.

Needs Windows 10 (1809) or 11, 64-bit, a microphone and an internet connection. Default shortcut: `Ctrl+Shift+Backspace`. To change it, click it in Settings and press the keys you want.

### Lighting support

ASTRO drives [OpenRGB](https://openrgb.org) for motherboards, RAM, graphics cards, keyboards, mice, strips and coolers, and talks to the Lian Li Uni Hub SL Infinity directly. It asks once how your fans light up (inside and outside, inside only, outside only) and fits themes and voice commands to that. Not every device is supported: see OpenRGB's [device list](https://openrgb.org/devices.html). Close vendor lighting apps, since two programs driving the same lights conflict. Motherboard ARGB headers that report no length are set to 60 LEDs.

The setup downloads OpenRGB 1.1 and the PawnIO 2.2.0 driver from their official releases, checks their SHA-256, installs them under Program Files and adds a logon task. OpenRGB only listens on `127.0.0.1`. Uninstalling ASTRO offers to remove OpenRGB; PawnIO has its own entry in Windows' installed apps.

### Safety

- The AI cannot run shell commands. It can only call a fixed list of tools with validated arguments, and risky ones (force close, Wi-Fi off, shutdown) ask first.
- Speech is recognised on your PC. See [PRIVACY.md](PRIVACY.md) for exactly what leaves it.

### Development

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m astro_ai
.venv\Scripts\python -m pytest
```

Build the installer (needs Inno Setup 6): `python tools/build_release.py`.
To release: raise `APP_VERSION` in `astro_ai/config.py`, commit, and push a matching tag such as `v1.0.1`. GitHub Actions tests, builds and publishes it, and installed copies see the update.

```
astro_ai/core/    storage, encrypted key, tools + validation, permissions, updater
astro_ai/brain/   Gemini client, local command understanding, tool-calling loop
astro_ai/voice/   shortcut, microphone, speech to text, spoken replies
astro_ai/rgb/     OpenRGB client, Lian Li hub driver, effects and themes
astro_ai/apps/    finding and starting apps      astro_ai/system/  windows, sound, Discord, web
astro_ai/ui/      QML window and overlay
```

Third-party software: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## المالك والمؤسس / Owner and founder

**EXTRA**: [TikTok @u.exz](https://www.tiktok.com/@u.exz), [Instagram @u_exz](https://www.instagram.com/u_exz)

## الرخصة / License

GPL-2.0-or-later. See [LICENSE](LICENSE).
