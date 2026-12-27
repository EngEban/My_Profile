# CI والاختبارات — المهمة 12

## ما تضيفه بوابات CI الجديدة

- **Backend:** كل الاختبارات مع تغطية `app` وحد أدنى 85% (المقاس عند الإضافة 89%)، وفحص عدم تقادم عقد API المولّد، وتقييم الوكيل دون اتصال، ودورة Alembic upgrade/downgrade/upgrade على SQLite.
- **PostgreSQL:** دورة Alembic كاملة على PostgreSQL 16 حقيقي في CI، ثم اختبار الصحة.
- **Frontend:** typecheck وبناء إنتاج وprerender وفحص وصولية `test:a11y` وتدقيق اعتماديات بمستوى high.
- **E2E:** بناء الواجهة وتشغيل الباك إند وVite preview ثم `test:e2e` على المسارات العربية والإنجليزية وملفات SEO وواجهات API العامة.
- **Docker:** بناء صورتي الباك إند والفرونت إند.

## خطوة اللصق اليدوية المطلوبة

اتصال GitHub الحالي لا يملك صلاحية كتابة ملفات workflows، لذلك الملف الجاهز للصق موجود في
`docs/ci-workflow-paste.yml`. الصقه كاملاً مكان محتوى `.github/workflows/ci.yml` على فرع
المهمة 12 ثم احفظ، وستعمل الوظائف الخمس على الـPR:

https://github.com/EngEban/My_Profile/edit/ci/tests-task12/.github/workflows/ci.yml

بعد اللصق يجب التأكد أن وظائف backend وpostgres-migrations وfrontend وe2e وdocker كلها
خضراء على رأس الـPR قبل الدمج. اختبار `backend/tests/test_ci_gates.py` يحرس وجود هذه
البوابات في ملف اللصق واعتماد `pytest-cov` في متطلبات التطوير.
