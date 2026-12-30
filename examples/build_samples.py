"""Rebuild the two matching demonstration files from invented text."""

import csv
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).parent
CASES = [
    (
        "انتظرت ساعتين ولم يحضر الطبيب وكانت الممرضة متعاونة",
        "I waited for two hours, the doctor did not arrive, and the nurse was helpful.",
        "I waited for one hour, and the nurse was helpful.",
        "I waited for two hours, the doctor did not arrive, and the nurse was helpful. The hospital was very clean.",
    ),
    ("ما عندي ألم", "I have no pain.", "I have pain.", "Nothing hurts."),
    ("الجرعة ٥ ملغ", "The dose is 5 mg.", "The dose is 5 g.", "The dose is 5 milligrams."),
    ("دفعت ١٬٢٥٠٫٥٠ ريال", "I paid 1,250.50 SAR.", "I paid 125 SAR.", "I paid 1250.5 riyals."),
    (
        "كان الموعد ١٤:٣٠",
        "The appointment was at 2:30 PM.",
        "The appointment was at 14:30.",
        "Booked for 3:30 pm.",
    ),
    (
        "موعدي بتاريخ ٢٠٢٦-٠٣-١٢",
        "My appointment is on 2026-03-12.",
        "My visit is on 2026-12-03.",
        "My booking is on 2026/03/12.",
    ),
    (
        "الممرضة مرة لطيفة",
        "The nurse was really kind.",
        "The nurse was nice, the nurse was nice.",
        "She was lovely.",
    ),
    ("ما وصلني الرد", "I did not receive a reply.", "I received an answer.", "I never got a response."),
    ("الاستقبال ممتاز", "Reception was excellent.", "", "Great reception."),
    ("التأمين غطى ٨٠٪", "Insurance covered 80%.", "Coverage was 60%.", "Insurance covered 80 percent."),
    (
        "سويت فحص الدم في المختبر",
        "I had a blood test in the lab.",
        "I went to the lab.",
        "I had blood work done in the laboratory.",
    ),
    (
        "وين الصيدلية؟",
        "Where is the pharmacy?",
        "Where is the pharmacy? It's on floor 3.",
        "Where is الصيدلية?",
    ),
    (
        "المكان نظيف وهادئ",
        "The place was clean and quiet.",
        "It was spotless and peaceful.",
        "The place was dirty.",
    ),
    (
        "الطبيب شرح لي النتيجة",
        "The doctor explained the result.",
        "The physician explained the result.",
        "The doctor explained the result and arranged surgery.",
    ),
    (
        "قعدت ساعة واحدة عند الباب",
        "I sat by the door for one hour.",
        "I sat by the door for two hours.",
        "I spent an hour by the door.",
    ),
    ("الدواء غير متوفر", "The medication is unavailable.", "The medicine is in stock.", ""),
    (
        "حجزت عن طريق App المستشفى",
        "I booked through the hospital app.",
        "I used the hospital App to book.",
        "I booked by phone.",
    ),
    (
        "ما فيه موعد اليوم",
        "There is no appointment today.",
        "There is an appointment today.",
        "No slots today.",
    ),
    ("الطوارئ كانت زحمة", "The emergency department was busy.", "The ER was crowded.", "It was busy."),
    ("رقم الغرفة ٢ ورقم الشباك ٢", "Room 2, counter 2.", "Room 2.", "Room 2, window 3."),
    (
        "كان الفحص بدون ألم",
        "The exam was painless.",
        "The exam hurt.",
        "The examination was without pain.",
    ),
    (
        "مو راضي عن الانتظار",
        "I am not happy with the wait.",
        "I am happy with the wait.",
        "I'm not satisfied with the wait.",
    ),
    ("لا يوجد رد", "There is no response.", "There is a response.", "Nobody answered."),
    (
        "لم يرد الطبيب على اتصالي",
        "The doctor didn't return my call.",
        "The doctor called me back.",
        "The physician did not respond.",
    ),
    ("ليس عندي تأمين", "I have no insurance.", "I have insurance.", "I'm not insured."),
    (
        "التقرير جاهز بعد يومين",
        "The report will be ready in two days.",
        "The report is ready.",
        "The report will be ready in 2 days.",
    ),
    (
        "سجلت في الاستقبال الساعة ٠٩:١٥",
        "I checked in at 09:15.",
        "I checked in at 9:15 am.",
        "I checked in at 9:50 am.",
    ),
    ("دفعت ۵۰ ريال", "I paid SAR 50.", "I paid $50.", "I paid 50 riyals."),
    ("المحلول ١٠ مل", "The solution is 10 ml.", "The solution is 10 mg.", "The solution is 100 ml."),
    (
        "تأخر الموعد ١٥ دقيقة",
        "The appointment was delayed 15 minutes.",
        "The appointment was delayed 15 minutes.",
        "The visit was delayed 50 minutes.",
    ),
    (
        "أحتاج نسخة من التقرير",
        "I need a copy of the report.",
        "I need a copy of the report. I need a copy of the report.",
        "Please send a duplicate of my report.",
    ),
    ("عندي حساسية", "I have an allergy.", "I have no allergies.", "I am allergic."),
    (
        "سألت عن موعد الجراحة",
        "I asked about the surgery appointment.",
        "I asked about the appointment.",
        "I asked when the operation was scheduled.",
    ),
    (
        "طلبوا أشعة سينية",
        "They requested an X-ray.",
        "They asked for an MRI.",
        "They ordered a radiograph.",
    ),
    (
        "المواقف بعيدة عن المدخل",
        "Parking is far from the entrance.",
        "Parking is near the entrance.",
        "Parking is far from the entrance, but free.",
    ),
    (
        "أرسلت رسالة SMS أمس",
        "I sent an SMS yesterday.",
        "I sent an SMS yesterday.",
        "I emailed them yesterday.",
    ),
    (
        "ما لقيت الطبيب في العيادة",
        "I couldn't find the doctor at the clinic.",
        "I found the doctor at the clinic.",
        "The doctor wasn't at the clinic.",
    ),
    (
        "الخدمة سريعة لا سيما في الصباح",
        "Service is fast, especially in the morning.",
        "Morning service is quick.",
        "Service is fast, especially in the morning.",
    ),
    ("انتظرت ثلاث ساعات", "I waited for three hours.", "I waited 3 hours.", "I waited for one hour."),
    (
        "الغرفة ٣٠٢ في الدور ٣",
        "Room 302 is on floor 3.",
        "Room 302 is on floor 2.",
        "On floor 3, room 302.",
    ),
    (
        "موعد المراجعة ٠٣/٠٤/٢٠٢٦",
        "The follow-up appointment is 03/04/2026.",
        "The visit is on 04/03/2026.",
        "The follow-up is 03/04/2026.",
    ),
    ("التطبيق يعلق كل شوي", "The app keeps freezing.", "The application freezes frequently.", ""),
    (
        "الصيدلية تفتح الساعة ٨:٠٠ ص",
        "The pharmacy opens at 8:00 am.",
        "The pharmacy opens at 8:00 pm.",
        "The pharmacy opens at 08:00.",
    ),
    (
        "قالوا لي انتظر دقيقتين",
        "They asked me to wait two minutes.",
        "They asked me to wait 2 minutes.",
        "They asked me to wait two hours.",
    ),
    (
        "الخصم ١٢٫٥٪",
        "The discount is 12.5%.",
        "The discount is 125%.",
        "The discount is 12.50 percent.",
    ),
    (
        "الممرضة شرحت طريقة استخدام الجهاز",
        "The nurse explained how to use the device.",
        "The nurse explained how to use the device and replaced it.",
        "They explained the device.",
    ),
    (
        "شكرًا لكم",
        "Thank you.",
        "Thanks.",
        "Thank you. The staff also offered us a free meal and transportation back to our home.",
    ),
    (
        "ما حسيت بألم بعد الفحص",
        "I didn't feel pain after the exam.",
        "I felt pain after the exam.",
        "I had no pain afterward.",
    ),
    (
        "وصلت إلى العيادة في الصباح وكان الاستقبال مزدحما. بعد تسجيل اسمي طلبت مني الممرضة الانتظار حتى ينتهي الطبيب من الزيارة السابقة.\nعدت إلى المكتب وسألت عن موعدي مرة أخرى.",
        "I arrived at the clinic in the morning and reception was busy. After check-in, the nurse asked me to wait until the doctor finished the previous visit.\nI returned to the desk and asked about my appointment again.",
        "I arrived in the morning.",
        "Reception was crowded when I arrived in the morning. A nurse asked me to wait for the doctor to finish the earlier visit after I signed in. I went back to ask about my appointment.",
    ),
    (
        "يوم وصلت ما كان فيه أحد عند الشباك وجلست أنتظر لين جاء الموظف واعتذر عن التأخير وساعدني أكمل الأوراق",
        "When I arrived, nobody was at the counter. I waited until the employee came, apologized for the delay and helped me with the paperwork.",
        "I arrived and waited.",
        "I waited at an empty counter until a staff member arrived, apologized and helped with the forms.",
    ),
    (
        "المختبر قريب من المصعد لكن اللوحات صغيرة وما قدرت أشوفها من آخر الممر",
        "The lab is near the lift, but the signs are small and I couldn't see them from the end of the corridor.",
        "The lab is close.",
        "The lab is by the elevator. The small signs were hard to read from the end of the hall.",
    ),
    (
        "قابلت الدكتور في العيادة ورجعت للصيدلية وقالوا لي الدواء متوفر",
        "I saw the doctor at the clinic and returned to the pharmacy, where they said the medicine was available.",
        "The medicine was available.",
        "I saw the physician and went back to the pharmacy. They said the medication was in stock.",
    ),
]
if __name__ == "__main__":
    rows = [["id", "source_ar", "reference_en", "model_a", "model_b", "model_c"]]
    for i, (source, a, b, c) in enumerate(CASES, 1):
        reference = a if i % 4 else ""
        if i == 13:
            reference = "An immaculate, tranquil setting."
        rows.append([f"S{i:03}", source, reference, a, b, c])
    with (ROOT / "sample.csv").open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    book = Workbook()
    for row in rows:
        book.active.append(row)
    book.save(ROOT / "sample.xlsx")
