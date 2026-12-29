# MY_PROFILE — معرض أعمال شخصي ونظام إدارة محتوى متكامل

مشروع Full-Stack مبني باستخدام **React 18 + TypeScript + Vite 7** للواجهة، و**FastAPI + SQLAlchemy + Alembic** للخلفية، مع **SQLite للتطوير المحلي** و**PostgreSQL للنشر عبر Docker**.

الهدف هو أن تتمكن من إدارة محتوى موقعك من لوحة الإدارة دون تعديل ملفات React عند إضافة مشروع أو مقال أو بحث أو صفحة محتوى مخصصة.


## 1. مكونات النظام

### الموقع العام

- الرئيسية، نبذة عني، المشاريع، تفاصيل المشاريع، الأبحاث، تفاصيل الأبحاث، المقالات، تفاصيل المقالات، المهارات، والتواصل.
- صفحات عامة مخصصة قابلة للإنشاء من لوحة التحكم باستخدام Page Builder، دون تعديل الكود.
- كل محتوى منشور يُقرأ من قاعدة البيانات، بينما المسودات والمحتوى المؤرشف لا يظهر للزوار.
- مسارات لغوية مستقلة: `/en/...` و`/ar/...` مع `lang` و`dir` مناسبين.
- هوية بصرية نحاسية داكنة بخطوط مستضافة ذاتيًا، تصميم متجاوب، وحالات تحميل وفراغ وخطأ وإعادة محاولة.
- وكيل ملف شخصي (Profile Agent): محادثة زوار ثنائية اللغة تجيب من محتوى CMS المنشور ومعرفة معتمدة من المالك، وتسجّل طلبات العملاء وتصنّفها كـ Leads لقرار المالك النهائي، ولا تعد أبدًا بسعر أو موعد أو قبول. مزود LLM متوافق مع OpenAI اختياري ومغلق افتراضيًا؛ الإجابات الحتمية تعمل دون أي مفتاح.
- خلاصة RSS للمقالات المنشورة (`/feed.xml`)، وهياكل HTML مولّدة مسبقًا (Prerender) للمسارات العامة السبعة باللغتين (14 هيكلًا)، وسكربت ما بعد النشر لتوليد صفحات التفاصيل المنشورة من الـ API العامل.

### لوحة الإدارة

- إحصائيات فعلية ومؤشر اكتمال الملف الشخصي بقواعد واضحة.
- إدارة الملف الشخصي وروابط التواصل والسيرة الذاتية.
- إدارة المشاريع والأبحاث والمقالات والمهارات والخبرات والتعليم والشهادات.
- صفحات مخصصة: إنشاء وتعديل وحذف، مسودة/منشور/مؤرشف، ترتيب الأقسام، معاينة، إعدادات SEO، والتحكم بظهورها في القائمة.
- إدارة مكتبة الوسائط ونصوص Alt وإعادة استخدام الصور.
- استقبال الرسائل وتغيير حالتها، وإدارة إعدادات الموقع.
- إدارة الدخول والجلسات وتغيير كلمة مرور المدير، مع تحقق بخطوتين اختياري (TOTP MFA) لحساب المدير.

### Backend والأمان

- REST API موثق عبر Swagger.
- مصادقة المدير في Cookie من نوع HttpOnly، وتجزئة كلمات المرور باستخدام Argon2.
- التحقق من الصلاحيات على الخادم، وليس بمجرد إخفاء عناصر الواجهة.
- تحديد محاولات تسجيل الدخول ورسائل التواصل في قاعدة البيانات حتى تشترك Workers في نفس الحالة.
- التحقق من امتداد الملف ونوع MIME وتوقيع محتوى الملف والحجم.
- Request ID في استجابة كل طلب وسجل آمن للأخطاء غير المتوقعة.
- تغييرات مخطط قاعدة البيانات تتم عبر Alembic فقط.

## 2. المتطلبات

- Python 3.11 أو أحدث (الصورة الرسمية في Docker تستخدم Python 3.12).
- Node.js 22 LTS (الإصدار المستخدم في CI وصورة Docker للواجهة؛ Vite 7 يتطلب Node 20.19+ أو 22.12+).
- npm.
- Git اختياري لإدارة المستودع.
- Docker Desktop عند الرغبة بالتشغيل عبر PostgreSQL وNginx.

## 3. التشغيل المحلي على Windows

### أ) إعداد FastAPI

من جذر المشروع افتح PowerShell:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item ..\.env.example .env
notepad .env
```

اضبط القيم المحلية التالية في `backend/.env` (واستخدم مفتاحًا عشوائيًا حقيقيًا):

```env
ENVIRONMENT=development
DATABASE_URL=sqlite:///./portfolio.db
SECRET_KEY=ضع-مفتاحًا-عشوائيًا-طويلًا-وفريدًا-هنا
ACCESS_TOKEN_EXPIRE_MINUTES=480
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
PUBLIC_SITE_URL=http://localhost:5173
UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=12
ADMIN_EMAIL=
ADMIN_PASSWORD=
```

إنشاء مفتاح عشوائي:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

طبّق جميع الترحيلات قبل تشغيل الخادم أو إنشاء حساب المدير:

```powershell
python -m alembic upgrade head
```

أنشئ حساب المدير (سيطلب كلمة المرور مرتين، بحد أدنى 12 حرفًا):

```powershell
python -m app.scripts.create_admin --email ebantbaeil2004@gmail.com
```

شغّل الخادم:

```powershell
uvicorn app.main:app --reload --port 8000
```

> إذا ظهرت رسالة أن مخطط قاعدة البيانات غير موجود، نفّذ `python -m alembic upgrade head`. التطبيق لا ينشئ أو يغير الجداول تلقائيًا وقت التشغيل.

### ب) إعداد React

افتح Terminal آخر من جذر المشروع:

```powershell
cd frontend
npm ci
npm run dev
```

المشروع يتضمن `package.json` و`package-lock.json`؛ ثبّت الاعتماديات بشكل قابل للتكرار باستخدام `npm ci` كما في النسخة الإنجليزية وCI.

### ج) روابط التطوير

| الخدمة | الرابط |
|---|---|
| الموقع العام | http://localhost:5173 |
| تسجيل دخول المدير | http://localhost:5173/admin/login |
| توثيق API | http://localhost:8000/docs |
| فحص الخدمة وقاعدة البيانات | http://localhost:8000/health |
| خريطة الموقع | http://localhost:8000/sitemap.xml |
| تعليمات محركات البحث | http://localhost:8000/robots.txt |

## 4. استخدام لوحة التحكم

1. افتح `/admin/login` وسجّل الدخول ببريد المدير وكلمة المرور.
2. من **Profile** أدخل اسمك ومسمّاك المهني ونبذتك وبيانات التواصل. لا توجد معلومات شخصية مفترضة في قاعدة البيانات.
3. من **Media Library** ارفع صورتك وملفاتك وصور مشاريعك. أضف Alt Text وصفيًا للصور.
4. من **Projects** أضف المشروع. اكتب المشكلة والحل ومساهمتك والمعمارية والقرارات والتحديات والنتائج، واربط الصور والتقنيات والروابط. استخدم Draft أثناء الإعداد ثم Publish عند الجاهزية.
5. أضف الأبحاث والمقالات والمهارات والخبرات والتعليم والشهادات من الأقسام المخصصة.
6. من **Pages** أنشئ صفحة عامة إضافية مثل Services أو Certifications. أضف أقسام Heading أو Markdown أو Image أو Callout أو Features أو Button، رتّبها، عاينها، واضبط اللغة وSEO والقائمة، ثم انشرها.
7. لا تظهر الصفحة المخصصة في الموقع أو Navigation حتى تصبح Published. وعند تفعيل Show in navigation يظهر رابطها تلقائيًا في رأس الموقع وتذييله.
8. من **Messages** اقرأ رسائل الزوار وغيّر حالتها إلى Read أو Archived. الرد يفتح برنامج البريد عبر `mailto:`؛ الإرسال من الخادم يحتاج مزود SMTP.
9. من **Settings** حدّث معلومات الموقع وإعداداته العامة وروابطه وSEO الافتراضي.

### أنواع كتل Page Builder

- Heading: عنوان قسم بمستوى H2 أو H3.
- Markdown: نص يدعم العناوين والقوائم والروابط وكتل الأكواد حسب محرر Markdown.
- Image: صورة مختارة من Media Library مع Caption وAlt Text.
- Callout: ملاحظة بارزة.
- Features: بطاقات ميزات من أسطر متعددة.
- Button: زر داخلي أو رابط آمن من نوع HTTP(S) أو mailto أو tel.

هذا Page Builder للصفحات المحتوائية العامة، وليس محررًا حرًا يعيد تصميم تخطيط كل صفحة React الأساسية أو يتيح تنفيذ HTML/JavaScript مخصص.

## 5. قاعدة البيانات والترحيلات

قاعدة SQLite الافتراضية للتطوير المحلي هي `backend/portfolio.db`. عند النشر عبر Docker تُستخدم PostgreSQL في Volume منفصل.

```powershell
cd backend
python -m alembic current
python -m alembic upgrade head
```

لا تحذف قاعدة البيانات لتطبيق تحديث. خذ نسخة احتياطية، ثم شغّل الترحيل الجديد. لا تستخدم `Base.metadata.create_all()` لتحديث مخطط قاعدة موجودة؛ التحديثات تضاف عبر ملفات Alembic.

## 6. النسخ الاحتياطية

### SQLite محليًا

من جذر المشروع:

```powershell
.\scripts\backup.ps1 -Mode sqlite
```

يُنشئ نسخة متسقة من قاعدة SQLite وأرشيفًا لمجلد `backend/uploads` عند وجوده داخل `backups/`.

### Docker / PostgreSQL

بعد تشغيل Docker Compose:

```powershell
.\scripts\backup.ps1 -Mode docker
```

يحفظ نسخة PostgreSQL وملفات الوسائط من الـ Volumes داخل `backups/`. احتفظ بنسخة خارج الجهاز، واختبر الاستعادة دوريًا؛ وجود ملف النسخة الاحتياطية وحده لا يثبت إمكانية استعادتها.

## 7. التشغيل عبر Docker Compose

1. انسخ `.env.example` إلى `.env` في جذر المشروع.
2. ولّد قيمًا فريدة لـ `POSTGRES_PASSWORD` و`SECRET_KEY` ولا تشاركها أو ترفع ملف `.env`. استخدم كلمة مرور PostgreSQL سداسية آمنة لتجنّب مشاكل ترميز URI، مثل `python -c "import secrets; print(secrets.token_hex(32))"`، ومفتاحًا مثل `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. عيّن `PUBLIC_SITE_URL` و`CORS_ORIGINS` إلى عنوان موقعك الفعلي.
4. للإنتاج خلف HTTPS، أبقِ `ENVIRONMENT=production` و`COOKIE_SECURE=true`، واجعل TLS ينتهي عند Reverse Proxy موثوق أمام Nginx. لا تنشر Backend مباشرة للعامة.
5. للتجربة المحلية عبر HTTP فقط، استخدم `ENVIRONMENT=development` و`COOKIE_SECURE=false` و`PUBLIC_SITE_URL=http://localhost:8080` و`CORS_ORIGINS=http://localhost:8080` في `.env`.
6. شغّل:

```powershell
docker compose up --build -d
```

ينفذ `backend/entrypoint.sh` ترحيلات Alembic تلقائيًا قبل تشغيل Uvicorn. انتظر حتى تصبح خدمة Backend healthy.

7. أنشئ المدير:

```powershell
docker compose exec backend python -m app.scripts.create_admin --email ebantbaeil2004@gmail.com
```

8. افتح `http://localhost:8080/admin/login` في التجربة المحلية.
9. بعد سلامة الخدمات، ولّد صفحات التفاصيل المنشورة مسبقًا بالأمر
   `sh scripts/prerender-postdeploy.sh` (راجع `docs/OPERATIONS.md`).

## 8. الاختبارات والبناء

يتضمن المستودع GitHub Actions workflow في `.github/workflows/ci.yml` بست وظائف عند Push أو Pull Request: backend (ruff + mypy، اختبارات pytest مع التغطية، فحص عقد API، تقييم الوكيل دون اتصال، ترحيلات صعودًا وهبوطًا، pip-audit)، وpostgres-migrations (الترحيلات والمجموعة الكاملة على PostgreSQL)، وfrontend (فحص الأنواع، البناء، prerender، فحص إمكانية الوصول، npm audit)، وe2e (اختبار دخان على الخادم والواجهة العاملين)، وdocker (بناء الصورتين)، وcompose (تشغيل المكدس الكامل وفحص الترويسات والخلاصة والوكيل).

محليًا:

Backend:

```powershell
cd backend
python -m pytest -q
python ..\scripts\agent_eval.py
```

Frontend:

```powershell
cd frontend
npm run typecheck
npm run build
npm run prerender
npm run test:a11y
```

فشل API واحد في الصفحة الرئيسية لا ينبغي أن يخفي بقية أقسامها. لا يزال عليك اختبار الموقع بعد التحديث في المتصفح بالعربية والإنجليزية، وفي الهاتف وسطح المكتب، وتجربة الدخول والرفع والنشر والنماذج.

## 9. SEO والأداء — حدود يجب معرفتها

- تتوفر عناوين ووصف وOpen Graph وCanonical وHreflang وStructured Data من جهة المتصفح للصفحات العامة التي توفر بياناتها.
- يدعم المحتوى المساند حقول ترجمة عربية للمهارات والمنهجية والنتائج البحثية والخبرة والتعليم والشهادات والموقع والملخص المهني.
- ينشئ FastAPI ملف Sitemap بالصفحات العامة المعروفة والمحتوى المنشور فقط، ويسمح لمحركات البحث بمسار `/api/v1/public/` ويمنع فهرسة مسارات الإدارة والمصادقة وباقي `/api` عبر robots.txt.
- الواجهة React SPA مع هياكل HTML مولّدة مسبقًا: البناء يولّد المسارات العامة السبعة بالإنجليزية والعربية (14 هيكلًا)، وسكربت `scripts/prerender-postdeploy.sh` يولّد صفحات التفاصيل المنشورة بعد النشر. لا يوجد SSR؛ المحتوى نفسه يُحمّل في المتصفح.
- تتوفر صور مرنة وLazy Loading في مواضع العرض الأساسية، لكن التحويل التلقائي الشامل إلى WebP/AVIF وضغط الصور في الخادم غير مفعّل افتراضيًا.
- لا توجد ادعاءات بإتمام اختبار Lighthouse أو Core Web Vitals على أجهزة حقيقية.

## 10. ميزات تحتاج مزودًا خارجيًا أو مرحلة تالية

- إرسال بريد SMTP وردود البريد من الخادم يحتاج إعداد مزود بريد (صندوق إشعارات Outbox مدمج ويبقى معطلًا حتى تُضبط إعدادات SMTP).
- مزود LLM اختياري لوكيل الملف الشخصي (مغلق افتراضيًا؛ الإجابات الحتمية لا تحتاج مفتاحًا).
- إعادة تعيين كلمة المرور بالبريد غير مفعلة؛ تغيير كلمة المرور متاح بعد تسجيل دخول المدير.
- جدولة نشر المقالات غير مفعلة.
- التخزين السحابي S3 غير مفعّل؛ التخزين الحالي محلي أو Docker Volume.
- Redis ليس مطلوبًا للـ rate limiting الحالي لأن الأحداث تحفظ في قاعدة البيانات؛ يمكن إدخاله مستقبلًا لتحسين الحمل عند كثرة الطلبات.
- SSR وتحويل الصور إلى WebP/AVIF وتحليلات الاستخدام المتقدمة تحتاج تنفيذًا واختبارًا منفصلين (الـ Prerender للهياكل وصفحات التفاصيل موجود كما هو موضح أعلاه).

## 11. الأمان قبل النشر

- لا ترفع ملفات `.env` أو قواعد البيانات أو الوسائط إلى GitHub.
- استخدم `SECRET_KEY` و`POSTGRES_PASSWORD` فريدين وقويين.
- استخدم HTTPS و`COOKIE_SECURE=true` في الإنتاج.
- حدد CORS على Origins موثوقة فقط.
- لا تفتح منفذ PostgreSQL أو Backend مباشرة للإنترنت؛ مرر الطلبات عبر Reverse Proxy.
- قيّد أحجام وأنواع الملفات واراقب مجلد الوسائط.
- خذ نسخًا احتياطية من قاعدة البيانات والوسائط، واختبر الاستعادة.
- حدّث Python وNode وحزم المشروع وفق سياسة تحديث واختبار قبل النشر.

## 12. بنية المجلدات

```text
My_Profile/
├── backend/
│   ├── app/                 # FastAPI routes, models, schemas, services
│   ├── agent_knowledge/     # Owner-approved persona + agent eval cases
│   ├── migrations/          # Alembic versions
│   ├── tests/               # Backend tests
│   ├── requirements.txt
│   ├── Dockerfile
│   └── entrypoint.sh
├── frontend/
│   ├── src/                 # React pages, layouts, components and styles
│   ├── scripts/             # Prerender, a11y and e2e checks
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
├── scripts/                 # Backup/restore, prerender-postdeploy, agent eval
├── docs/                    # Operations, API contract, profile-agent guides
├── .github/workflows/       # CI (six jobs)
├── docker-compose.yml
├── .env.example
├── README.md
└── README_AR.md
```
