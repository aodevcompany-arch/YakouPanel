# YakouPanel — Traccar + SSL Deployment
معالج تشغيل واستكمال للإصدار الأصلي **V2.0 Unified Native RC1**، وليس إعادة كتابة للنواة ولا ادعاء بإصدار إنتاجي معتمد.

## 1. قبل التثبيت
- VPS جديد ومعزول Ubuntu 24.04 LTS أو Debian 13 بمعمارية amd64، صلاحية sudo، ويفضل 8 GB RAM مع مساحة كافية للبناء.
- عنوان IPv4 عام ثابت. في AWS استعمل Elastic IP إذا توفر.
- أنشئ ستة سجلات A مختلفة تشير مباشرة إلى نفس IPv4: لوحة التحكم (مثال panel.example.com)، بريد اللوحة (mail.panel.example.com)، GPS (gps.example.com)، Webmail، ns1 وns2.
- هذا الإصدار يتطلب DNS only وألا يوجد سجل AAAA متعارض. سجل A لا ينشئ تفويض nameserver أو إعداد MX/PTR تلقائياً؛ اضبطها منفصلاً عند الحاجة.
- اسمح بـ TCP 80 و443 و8443 في جدار حماية VPS/مجموعة أمان AWS، وSSH للإدارة من مصادر موثوقة. راجع منافذ البريد وDNS عند تفعيل خدماتها. لا تنشر MariaDB أو Redis أو واجهة Traccar المحلية على الإنترنت.
- اختر منفذ GPS الصحيح وفق نوع جهاز التتبع الذي تملك تصريحاً بإدارته. مثال 5055/tcp لتطبيق Traccar Client؛ لا تفتح نطاق منافذ واسعاً بلا حاجة.
- خذ snapshot قبل البدء. شغّل من مستخدم SSH عادي وليس root.

## 2. التثبيت
من مجلد يحتوي على المعالج، نفّذ:

```bash
bash YakouPanel-GPS-SSL-Deploy.sh plan
bash YakouPanel-GPS-SSL-Deploy.sh install
```

المعالج يحمّل ZIP الأصلي من commit ثابت، يفحص الحجم وهوية Git blob وCRC ثم يتحقق من SHA256SUMS المرفق. هذه فحوص سلامة، وليست توقيع إصدار مستقل. بعد ذلك يشغّل preflight وemployee-install.sh الرسمي داخل الحزمة. يقوم المثبت الأصلي ببناء النواة وواجهة GPS الأصلية قبل تعديل الخدمات، ويطلب تأكيد INSTALL.

الحزمة نفسها تحتوي على Traccar 6.18.1 مع MariaDB معزولة وواجهة YakouGPS Native مثبتة، بالإضافة إلى Nginx reverse proxy وLet's Encrypt وRoundcube. تختلف مدة البناء حسب موارد VPS والإنترنت.

## 3. التشخيص وإكمال التثبيت
إذا ظهر خطأ بعد تثبيت النواة، لا تعاود تثبيت النظام أو حذف البيانات.

```bash
bash YakouPanel-GPS-SSL-Deploy.sh status
```

إذا أظهر التشخيص أن TLS للوحة أو البريد غير مفعل، تأكد من DNS والوصول الخارجي وحالة حدود إصدار الشهادات قبل اتخاذ خطوة جديدة:

```bash
bash YakouPanel-GPS-SSL-Deploy.sh ssl
```

سيطلب المعالج تأكيد ENABLE-TLS. يستعمل أمر panel-cert الخاص بالنواة ولا يستعمل force-renewal.

لاستكمال خدمات GPS/Webmail بعد إصلاح السبب:

```bash
bash YakouPanel-GPS-SSL-Deploy.sh resume
bash YakouPanel-GPS-SSL-Deploy.sh status
bash YakouPanel-GPS-SSL-Deploy.sh renew-test
```

إذا كانت بيانات AutoSuite محفوظة، يستخدمها معالج resume كما هي. أما إذا تعطل المثبت قبل حفظ الإعدادات، فيطلب القيم صراحة ويتحقق أولاً من أصول GPS الأصلية. لا يستبدل قواعد البيانات أو يعيد تثبيت النواة. لا تستعمل resume لتغيير المنافذ أو الدومينات الأصلية.

## 4. التحقق الحقيقي
- افتح لوحة التحكم بعنوان https://PANEL:8443/yakou-admin/ وGPS بعنوان https://GPS/.
- تحقق من شهادة كل دومين خارج VPS، ومن أن HTTP يعيد التوجيه إلى HTTPS.
- سجل الدخول بحساباتك، وجرب جهاز GPS فعلياً. بيانات المشرف الأول لـ GPS إن أنشأها المثبت تكون في ملف root-only داخل /opt/yakou-apps/traccar؛ لا ترسل كلمة السر في المحادثة.
- SSL الخاص بالويب/API لا يشفر تلقائياً بروتوكول بيانات جهاز GPS. اختر إعدادات أمان الجهاز المناسبة.
- حالة جاهزية AutoSuite المحلية ليست دليلاً على نجاح كل خدمات البريد أو وصول أجهزة GPS الخارجية.

## نطاق الاختبار
اختُبر syntax وhelp وplan تفاعلياً، بما في ذلك رفض IPv4 غير صالح، والمنفذ غير الصالح، والدومين المكرر. في بيئة العمل لم يُشغّل مثبت النواة على VPS حقيقي، ولم تُجر تجربة إصدار شهادة فعلية أو اتصال جهاز GPS. الإصدار الأصلي RC1 يشترط بناءً كاملاً واختبارات قبول ميدانية، ولا يدعم الترقية المباشرة فوق سيرفر إنتاج موجود.

المراجع الرسمية:
- https://www.traccar.org/secure-connection/
- https://www.traccar.org/client-configuration/
- https://www.traccar.org/identify-protocol/
- https://certbot.eff.org/instructions
