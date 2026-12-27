# CI والاختبارات — المهمتان 12 و19

## بوابات CI

- **Backend:** ruff وmypy (الإعدادات في `backend/pyproject.toml`)، وكل الاختبارات مع تغطية `app` وحد أدنى 85%، وفحص عدم تقادم عقد API المولّد، وتقييم الوكيل دون اتصال، ودورة Alembic upgrade/downgrade/upgrade على SQLite.
- **PostgreSQL:** دورة Alembic كاملة على PostgreSQL 16 بترميز UTF-8، ثم مجموعة الاختبارات كاملة على PostgreSQL (لا اختبار الصحة فقط).
- **Frontend:** typecheck وبناء إنتاج وprerender وفحص وصولية `test:a11y` وتدقيق اعتماديات بمستوى high.
- **E2E:** بناء الواجهة وتشغيل الباك إند وVite preview ثم `test:e2e` على المسارات العربية والإنجليزية وملفات SEO وواجهات API العامة.
- **Docker:** بناء صورتي الباك إند والفرونت إند.
- **Compose:** تشغيل الستاك الكامل بأسرار مؤقتة وانتظار الصحة، ثم فحص هيدرز الأمان بما فيها `microphone=(self)`، و`/feed.xml` و`/sitemap.xml`، وجلسة وكيل مع رسائل، وأن `X-Forwarded-For` المزوّر لا يفتح حدّ IP جديداً، ثم `scripts/prerender-postdeploy.sh` وفحص صفحة تفاصيل منشورة.

## ملف الـworkflow الحقيقي هو البوابة

اختبار `backend/tests/test_ci_gates.py` يحرس وجود هذه البوابات في
`.github/workflows/ci.yml` نفسه، ونسخة اللصق القديمة
`docs/ci-workflow-paste.yml` حُذفت. اتصال GitHub الحالي لا يملك صلاحية كتابة
ملفات workflows، فعند تغيير الـworkflow يُلصق الملف الجديد كاملاً يدوياً مكان
`.github/workflows/ci.yml` على فرع المهمة ثم يُحفظ، وبعدها يجب التأكد أن كل
الوظائف خضراء على رأس الـPR قبل الدمج.
