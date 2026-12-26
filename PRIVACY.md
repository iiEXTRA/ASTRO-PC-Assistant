# الخصوصية / Privacy

<div dir="rtl">

- **صوتك ما يطلع من جهازك.** التعرف على الكلام يصير عندك.
- **نص الأمر** يروح لـ Gemini (قوقل) إذا الأمر يحتاج فهم، ومعه آخر كم أمر ونتيجة التنفيذ (مثل أسماء البرامج أو القنوات اللي طلبتها)، وأسماء الأوضاع اللي حفظتها. في الخطة المجانية ممكن قوقل تستخدم البيانات لتحسين خدماتها حسب شروطها.
- **نص الرد** يروح لخدمة الصوت من مايكروسوفت عشان ينطقه، إلا إذا طفيت الرد بالصوت.
- البحث في يوتيوب يروح ليوتيوب، والبحث عن تحديث يروح لقيت هب، والتحميل من Hugging Face وPyPI وCodeberg وGitHub.
- **سجل المتصفح:** إذا طلبت «آخر مقطع شفته» أو «آخر أغنية سمعتها» أو قائمة تشغيل، يقرا روابط يوتيوب بس من سجل متصفحاتك، وعلى جهازك. اسم المقطع أو قائمتك يطلع لك في الشاشة، وما يروح للذكاء ولا لخدمة الصوت. وقوائمك المحفوظة يقراها من صفحة قوائمك في متصفحك، ويحفظ أسماءها في جهازك بس، بدون كلمة مرورك ولا دخول لحسابك. يوتيوب بس ينسأل عن الاسم، لأنه هو اللي بيفتحه.
- مفتاحك وإعداداتك وسجل أوامرك في جهازك بس، والمفتاح مشفّر. ما فيه إحصائيات ولا تتبع.

</div>

- Your **voice never leaves the PC**; speech is recognised locally.
- The **text of a command** goes to Google Gemini when the command needs the AI, with the last few commands and tool results (for example app or channel names) and the names of your saved modes. On the free tier Google may use this data under its own terms.
- The **text of replies** goes to Microsoft's Edge speech service to be spoken, unless spoken replies are off.
- YouTube searches go to YouTube, update checks to GitHub, and downloads come from Hugging Face, PyPI, Codeberg and GitHub.
- **Browser history:** only when you ask for the last video you watched or song you heard, or for a playlist, and only YouTube addresses, read on this PC. The title is shown on screen; it goes neither to the AI nor to the speech service. Your saved playlists are read off the playlists page as your own browser shows it, and their names are kept in a file on this PC; no password or account access is involved. Only YouTube itself is asked for the name of the video or playlist.
- Your key (encrypted with DPAPI), settings and command history stay in `%APPDATA%\ASTRO AI`. No analytics, no tracking.
