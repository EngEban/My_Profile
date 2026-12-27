# إعداد MFA وSMTP والنسخ الاحتياطي المجدول

هذا الدليل يجهّز التشغيل من الكود الحالي. لا تضع أي سر في Git أو المحادثة، ولا تفعّل الخدمات إلا من حساباتك وبيئة النشر الخاصة بك.

## 1) MFA لحساب المدير

الكود يدعم TOTP من تطبيق مصادقة، وحقل الرمز موجود في صفحة تسجيل الدخول.

1. سجّل الدخول إلى لوحة التحكم بحساب المدير.
2. من جلسة المدير نفسها نفّذ طلب `POST /api/v1/auth/mfa/setup`.
3. أضف `provisioning_uri` أو السر المعروض مرة واحدة إلى تطبيق المصادقة، واحفظه في مدير كلمات مرور؛ لا تلصقه في المحادثة أو المستودع.
4. نفّذ `POST /api/v1/auth/mfa/enable` بجسم `{"code":"123456"}` مستبدلاً الرقم بالرمز الحالي من التطبيق.
5. سجّل الخروج ثم الدخول بالبريد وكلمة المرور ورمز المصادقة للتحقق.
6. للتعطيل عند الحاجة: `POST /api/v1/auth/mfa/disable` بكلمة المرور ورمز حالي.

تنبيهات:
- السر مشفّر بمفتاح مشتق من `SECRET_KEY`؛ تدوير `SECRET_KEY` يتطلب إعادة تسجيل MFA.
- لا توجد رموز استرداد MFA في الكود الحالي، فاحتفظ بنسخة آمنة من إعداد التطبيق أو السر قبل التفعيل.
- بعد التفعيل أو التعطيل تُبطل الجلسات الحالية ويجب تسجيل الدخول من جديد.

## 2) SMTP لتنبيهات رسائل التواصل

الإشعار معطّل افتراضياً ولا يمنع استقبال الرسالة إذا فشل الإرسال.

1. أنشئ حساب/مفتاح SMTP عند مزود البريد الذي تختاره، ويفضل كلمة مرور تطبيق مخصصة لا كلمة مرور الحساب الأساسية.
2. في ملف `.env` الخاص ببيئة النشر فقط ضع القيم التالية، ولا ترفع الملف إلى Git:

```env
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_USE_TLS=true
NOTIFY_EMAIL_TO=
```

3. أعد تشغيل خدمة backend بعد تعديل البيئة.
4. أرسل رسالة تجريبية من نموذج التواصل وتحقق من وصول التنبيه إلى `NOTIFY_EMAIL_TO` ومن ظهور الرسالة في لوحة التحكم.
5. إذا لم يصل التنبيه راجع سجلات backend؛ فشل SMTP يُسجّل ولا يكسر استقبال الرسالة.

ملاحظة: هذا إعداد تنبيهات واردة فقط، وليس إرسال ردود من لوحة التحكم.

## 3) النسخ الاحتياطي الخارجي المجدول بـ rclone

الأدوات موجودة: `scripts/backup.sh` للنسخة المحلية، و`scripts/backup-external.sh` للنسخ الخارجي، ووحدتا systemd في `scripts/systemd/`.

1. ثبّت `rclone` على الخادم ونفّذ `rclone config` لإنشاء remote لحساب التخزين الذي تختاره. بيانات الاعتماد تبقى في إعداد rclone على الخادم.
2. أنشئ `/etc/portfolio-backup.env` بصلاحيات مقيدة، مثلاً:

```env
BACKUP_RCLONE_REMOTE=myremote:portfolio-backups
BACKUP_MODE=docker
BACKUP_PASSPHRASE=
BACKUP_RETENTION_DAYS=30
```

ضع عبارة تشفير قوية واحفظها منفصلة عن النسخ؛ بدونها لن تستطيع فك النسخ المشفرة.

3. عدّل مسارات `scripts/systemd/portfolio-backup.service` إذا لم يكن المشروع في `/opt/my-profile`، ثم انسخ الوحدتين إلى `/etc/systemd/system/`.
4. فعّل المؤقّت:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now portfolio-backup.timer
systemctl list-timers portfolio-backup.timer
```

5. شغّل نسخة يدوية للتحقق:

```sh
sudo systemctl start portfolio-backup.service
sudo journalctl -u portfolio-backup.service -n 100 --no-pager
rclone lsf myremote:portfolio-backups
```

6. اختبر الاستعادة دورياً على بيئة مؤقتة منفصلة باستخدام `scripts/restore.sh`؛ وجود الملفات وحده لا يثبت قابلية الاستعادة.

بديل cron:

```cron
15 3 * * * BACKUP_RCLONE_REMOTE=myremote:portfolio-backups BACKUP_MODE=docker sh /opt/my-profile/scripts/backup-external.sh
```

## قائمة تحقق قبل الإطلاق

- [ ] MFA مفعّل ومجرّب بعد تسجيل خروج ودخول.
- [ ] سر MFA محفوظ بأمان خارج الخادم.
- [ ] SMTP يرسل تنبيهاً تجريبياً والرسالة تظهر في اللوحة.
- [ ] نسخة rclone ظهرت خارج الخادم مع ملفات `.sha256`.
- [ ] استعادة تجريبية نجحت على بيئة مؤقتة.
- [ ] لا توجد أسرار في Git أو `.env.example`.
