# عقد API وTanStack Query

## مصدر الحقيقة

- مخططات الإدخال والاستجابة في FastAPI/Pydantic هي مصدر الحقيقة.
- كل عملية تحت `/api/v1/` تعلن `response_model` صريحاً، لذلك تظهر الاستجابة الناجحة في OpenAPI بدل مخطط فارغ.
- سجلات CMS تسمح بحقول إضافية لأن كل مورد له أعمدة مختلفة، لكن الغلاف والحقول المستقرة مكتوبة الأنواع.
- `frontend/src/api/generated.ts` مولّد من OpenAPI ولا يُحرّر يدوياً.

## توليد الأنواع

من جذر المستودع وبعد تفعيل بيئة الباك إند:

```bash
python scripts/generate_api_contract.py
python scripts/generate_api_contract.py --check
```

أو من مجلد الواجهة:

```bash
npm run generate:api
npm run check:api
```

## جلب البيانات

- `QueryClientProvider` مركّب في `frontend/src/main.tsx`.
- القراءات تمر عبر `useApiQuery` ومفاتيح `queryKeys` في `frontend/src/api/query.ts`.
- الاستجابات الناجحة غير GET تبطل مفاتيح `['api']` تلقائياً، باستثناء محادثة الوكيل العامة حتى لا يعاد جلب الموقع مع كل رسالة.
- أخطاء 4xx لا تُعاد محاولتها؛ أخطاء الشبكة و5xx تُعاد مرتين كحد أقصى.
- استطلاع رسائل الوكيل يبقى منطقاً خاصاً بالمكون لأنه يعتمد على ترويسة الجلسة والتراجع عند الخمول وإخفاء التبويب، لكن ردوده مكتوبة بأنواع العقد وعمليات الإرسال تستخدم TanStack mutations.
