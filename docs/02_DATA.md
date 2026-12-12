# Abo Setta — Data Verification

**تاريخ المراجعة:** 2026-12-11  
**النطاق:** منشأ الـbackup واتساقه الداخلي مبدئيًا؛ مش اعتماد إن الأرقام تمثل التشغيل الحقيقي للشركة.  
**الملف الخام:** `data/raw/AboSetta_FULL_Backup_Realistic_Fictional_Names_2026-12-10.json` — READ-ONLY.

## الحكم التنفيذي

**مصدر البيانات غير موثّق.** أفضل توصيف حاليًا: نسخة demo/synthetic أو نسخة تشغيلية بأسماء مستبدلة؛ مفيش دليل كافي يثبت إنها export حقيقي من نظام Abou Setta. أمير أجاز استخدامها في المشروع لتطوير ديمو/تمرين، لكن ماينفعش ننسب نتائجها لمبيعات الشركة أو عملائها الحقيقيين قبل تأكيد صاحب النظام.

أمير أجاز استخدامها للمشروع. اسم الملف نفسه يحتوي `Realistic_Fictional_Names`، والـJSON لا يحتوي `sourceSystem` أو `sourceApplication` أو `companyId` أو سجل يثبت مين صدّره. حقل `db` يحتوي اسمًا متعلقًا بـAboSetta، لكنه لا يثبت المصدر. مجلد المشروع لا يحتوي app source أو export manifest أو ملاحظة anonymization.

إشارة إضافية ضعيفة: فيه 3 فروع في الملف، لكن ولا اسم/عنوان منها طابق أسماء/مواقع الفروع المنشورة في [دليل الفروع](https://dalil140.com/branches/en/418215-abou-setta-trade-spare-parts) عند المقارنة النصية. ممكن يكون فيه أسماء داخلية أو اختلاف تهجئة، لذلك دي قرينة وليست إثباتًا إن البيانات مزيفة. ما قارنتش أو عرضتش أسماء العملاء أو الموردين أو أرقام التواصل.

## اتساق داخلي: جيد جزئيًا، لكنه لا يثبت الأصالة

- نسخة JSON version 4؛ `createdAt` هو `2026-12-10T23:00:00Z`. فيها 25 collection بإجمالي 5,097 صفًا.
- الـcollections التي تستخدم `id` لا يظهر فيها نقص أو تكرار IDs؛ `settings` تستخدم `key` بدل `id` وتحتاج اعتماد `key` كـgrain/identifier.
- `subtotal - discount` يساوي `total` لكل الفواتير الـ404 ضمن سماحية 0.02 في الفحص الأولي.
- علاقات الأطراف polymorphic: الفواتير 171 `customer` و229 `importer` و4 `supplier`. `accountPartyId` يطابق كيانًا من `customers` للنوع customer، ومن `suppliers` للنوع importer/supplier. `customerId` لا يصلح كـjoin موحد لكل الأنواع.
- جودة بعض الحقول ضعيفة: 70 من 72 `supplierPurchases` بلا `status`، و71 بلا `branchId`؛ و185 من 404 فاتورة بلا `branchId`.
- 24 فاتورة customer من نوع `amountOnly` بلا line items. فيه 2,010 line items إجمالًا في الفواتير و242 في مشتريات الموردين.
- تاريخ `invoiceDate` يمتد من 2026-10-02 إلى 2026-12-10. تاريخ `ledger.date` يبدأ 2026-03-13، بينما `ledger.createdAt` يبدأ في أكتوبر؛ ده محتاج تفسير لأن تاريخ القيد وتاريخ تسجيله مش نفس الشيء.
- من 256 `inventoryMovements` فيه 247 حركة `supplier_purchase`، و5 عكس حذف، و4 تعديل شراء. مفيش نوع حركة بيع ظاهر في النسخة، وجدول `categories` فاضي ولا يظهر حقل category في `products`.

الاتساق ده مناسب لنسخة نظام متماسكة أو بيانات مولّدة بعناية. لا يثبت إن المعاملات حصلت فعلًا.

## فهرس الـcollections والـgrain المبدئي

أعداد الصفوف محسوبة من الملف. الـgrain وصف أولي من أسماء الحقول؛ لسه محتاج تثبيت كامل مع schema أو صاحب النظام.

| Collection | Rows | Grain مبدئي / ملاحظة |
|---|---:|---|
| users | 1 | حساب مستخدم؛ فيه `passwordHash` |
| customers | 44 | صف لكل customer |
| products | 181 | صف لكل product/SKU؛ مفيش category واضح |
| categories | 0 | فاضي |
| sales | 6 | بيانات مندوبين/أهداف؛ مش fact table للمبيعات |
| suppliers | 106 | جهات supplier/importer |
| invoices | 404 | صف لكل invoice header؛ الأصناف nested في `items` |
| ledger | 302 | صف لكل حركة حساب/تسوية |
| expenses | 57 | صف لكل expense |
| returns | 1 | صف لكل return مسجل |
| notifications | 404 | سجل إشعار |
| audit | 1,222 | سجل audit event |
| approvals | 1,853 | سجل approval/request |
| scheduledReports | 0 | فاضي |
| settings | 3 | إعدادات؛ الهوية الظاهرة `key` |
| branches | 3 | صف لكل branch/location |
| inventoryBalances | 181 | صف لكل product/location؛ 181 منتج وموقع واحد في اللقطة |
| inventoryMovements | 256 | صف لكل حركة مخزون |
| stockTransfers | 0 | فاضي |
| cycleCounts | 0 | فاضي |
| treasuryAdditions | 1 | صف لكل إضافة خزينة |
| partners | 0 | فاضي |
| partnerTransactions | 0 | فاضي |
| supplierPurchases | 72 | صف لكل purchase header؛ الأصناف nested في `items` |
| accountOffsets | 0 | فاضي |

## تعريفات مبدئية للاستخدام التحليلي

بناءً على تفويض أمير، هنستخدم التعريفات دي مؤقتًا ونكتبها في مكان واحد قبل بناء أي KPI:

- **Invoice count:** عدد `invoice.id` على مستوى الرأس، لا عدد الـitems.
- **Operational invoice:** نستبعد `status=cancelled` ونعرض الإلغاءات منفصلة.
- **Party reporting:** نفصل `customer`, `importer`, و`supplier` دائمًا. ما نجمعهمش تحت `revenue` قبل ما نثبت اتجاه المعاملة.
- **Customer invoice value:** ممكن يدخل فيه `amountOnly` لو الفاتورة customer وغير ملغاة؛ تحليل SKU/qty يستبعده لأنه بلا line items.
- **Purchase value:** نعرض `supplierPurchases` منفصلًا، ونبيّن missing status بدل افتراض حالة غير موجودة.
- **Date:** `invoiceDate` هو تاريخ العملية المحتمل؛ `createdAt` وقت إدخال السجل. نستخدم كل واحد لغرضه ونراجع السجلات backdated قبل نشر trend.
- كل headline metric عليه tag: `computed` / `scenario` / `hypothesis`.

## محتوى الكتالوج مقابل نشاط الشركة المنشور (computed، 2026-12-11)

- أسماء الأصناف في الكتالوج وبنود الفواتير (2,191 اسم) خامات تزيين/كرافت: ورد، ترتر، الماظ، ستان، رازين، خرز، تل. كلمات قطع الغيار شبه معدومة.
- بنود الفواتير الـ1,975 كلها `manual` بدون `productId` (885 اسم مختلف بعد التطبيع)؛ مطابقة حرفية 23 اسم (10.2% من الصفوف) وتقريبية ≥0.8 تضيف 76 اسم (5.6%).
- `salePrice`=0 و`needsSetup`=true لكل الـ181 صنف، و`costPrice`=0 في بنود البيع؛ التكلفة موجودة في مشتريات الموردين فقط (242 بند متطابقين 100% مع الكتالوج).
- 1,853 approval كلها `pending` من نوع `manual_product`.

الأثر: النشاط اتعاد تحديده من الداتا (خامات حرف وتزيين) في `01_BUSINESS.md`، وبحث الشاحنات في `archive/`. تفسير `importer` = عميل جملة بالآجل (`hypothesis`، 3 أدلة)؛ بيتأكد بالـledger aging. التفاصيل والأثر على الموديلات في `PROGRESS.md`.

## الخلاصة وGate 2

- [x] الملف اتقرأ كـJSON سليم، واتسجلت metadata والصفوف دون تعديل الخام.
- [x] اتعملت فحوص أولية للـIDs، الروابط، التواريخ، line items، ومطابقة totals.
- [ ] مصدر الملف واتصاله بنظام الشركة مؤكدين.
- [ ] grain والعلاقات موثقة لكل collection، وتعريفات `importer/supplier` مؤكدة من صاحب النظام.
- [ ] nulls والقيم الغريبة والمقاييس الرئيسية متراجعة من خلال profile قابل لإعادة التشغيل.
- [ ] أسباب غياب حركات البيع والفروع وحالات الشراء معروفة.

**Gate 2 لسه مفتوح.** الحكم الحالي: الداتا منظمة داخليًا في أجزاء مهمة، لكنها غير مُثبتة المصدر وفيها نواقص تمنع اعتبارها صورة كاملة عن نشاط الشركة.
