"""Interface text. Each entry is (Georgian, English)."""
from flask import session

TEXT = {
    "tagline": ("შენი კურსების საერთო ეზო", "The shared courtyard for your courses"),
    "intro": ("კონსპექტები, კითხვები და რჩევები ერთ ადგილას.",
              "Notes, questions and advice for each course, kept in one place."),
    "courses": ("კურსები", "Courses"), "my_courses": ("ჩემი კურსები", "My courses"),
    "all_courses": ("ყველა კურსი", "All courses"),
    "no_courses": ("ჯერ არცერთ კურსში არ ხარ. აირჩიე ქვემოთ ან დაამატე ახალი.",
                   "You haven't joined a course yet. Pick one below or add your own."),
    "none_found": ("ვერაფერი მოიძებნა.", "No courses to show."),
    "ephemeral_note": ("აქ ყველაფერი 24 საათში იშლება.", "Everything here is deleted after 24 hours."),
    "ephemeral_empty": ("ახლა სიჩუმეა. დაწერე პირველმა.", "It's quiet right now. Say something first."),
    "course_empty": ("ჯერ არაფერია. ატვირთე კონსპექტი ან დასვი კითხვა.",
                     "Nothing here yet. Upload your notes or ask a question."),
    "login": ("შესვლა", "Log in"), "logout": ("გასვლა", "Log out"),
    "register": ("რეგისტრაცია", "Sign up"),
    "username": ("მომხმარებლის სახელი", "Username"), "email": ("ელფოსტა", "Email"),
    "password": ("პაროლი (მინიმუმ 8 სიმბოლო)", "Password (at least 8 characters)"),
    "password_short": ("პაროლი", "Password"),
    "have_account": ("უკვე გაქვს ანგარიში?", "Already have an account?"),
    "new_here": ("პირველად ხარ აქ?", "New here?"),
    "search": ("ძებნა", "Search"), "search_courses": ("მოძებნე კურსი", "Search courses"),
    "search_posts": ("მოძებნე ამ კურსში", "Search this course"),
    "add_course": ("კურსის დამატება", "Add a course"),
    "course_name": ("კურსის სახელი", "Course name"), "faculty": ("ფაკულტეტი", "Faculty"),
    "join": ("შემოერთება", "Join"), "leave": ("კურსიდან გასვლა", "Leave course"),
    "join_to_post": ("დასაწერად შემოუერთდი კურსს.", "Join this course to post, comment and vote."),
    "members": ("წევრი", "members"), "posts": ("პოსტი", "posts"),
    "new_post": ("ახალი პოსტი", "New post"), "write": ("დაწერე რამე", "Write something"),
    "attach": ("ფაილი (არასავალდებულო, 20 MB-მდე)", "File (optional, up to 20 MB)"),
    "publish": ("გამოქვეყნება", "Post"), "type": ("ტიპი", "Type"),
    "question": ("კითხვა", "Question"), "notes": ("კონსპექტი", "Notes"),
    "exam": ("გამოცდა", "Exam prep"), "other": ("სხვა", "Other"), "all": ("ყველა", "All"),
    "exam_rule": ("ატვირთე მხოლოდ ლექტორის მიერ გასაჯაროებული მასალა.",
                  "Only upload exam material the lecturer has released."),
    "top": ("საუკეთესო", "Top"), "new": ("ახალი", "New"),
    "comments": ("კომენტარი", "comments"), "comment": ("კომენტარი", "Comment"),
    "reply": ("პასუხი", "Reply"), "send": ("გაგზავნა", "Send"),
    "delete": ("წაშლა", "Delete"), "deleted": ("წაშლილია", "Deleted"),
    "delete_sure": ("წავშალოთ? ამას ვერ დააბრუნებ.", "Delete this? It can't be undone."),
    "report": ("დარეპორტება", "Report"), "reason": ("რა არის პრობლემა?", "What's wrong with it?"),
    "reported": ("მადლობა, მოდერატორი ნახავს.", "Thanks, a moderator will look at it."),
    "moderation": ("მოდერაცია", "Moderation"), "keep": ("დატოვება", "Keep post"),
    "no_reports": ("რეპორტები არ არის.", "No open reports."),
    "upvote": ("მოწონება", "Upvote"), "downvote": ("არ მომწონს", "Downvote"),
    "left": ("დარჩა", "left"), "h": ("სთ", "h"), "m": ("წთ", "m"), "d": ("დღე", "d"),
    "ago": ("წინ", "ago"), "just_now": ("ახლახან", "just now"), "back": ("უკან", "Back"),
    "err_login": ("სახელი ან პაროლი არასწორია.", "Wrong username or password."),
    "err_username": ("სახელი: 3-30 სიმბოლო, ლათინური ასოები, ციფრები და _.",
                     "Usernames are 3 to 30 letters, numbers or underscores."),
    "err_email": ("შეამოწმე ელფოსტის მისამართი.", "Check the email address."),
    "err_domain": ("გამოიყენე უნივერსიტეტის ელფოსტა.", "Use your university email."),
    "err_password": ("პაროლი ძალიან მოკლეა.", "That password is too short."),
    "err_taken": ("ეს სახელი ან ელფოსტა უკვე დაკავებულია.", "That username or email is taken."),
    "err_course": ("შეავსე ორივე ველი (80 სიმბოლომდე).", "Fill in both fields, up to 80 characters each."),
    "err_text": ("დაწერე ტექსტი, 5000 სიმბოლომდე.", "Write some text, up to 5,000 characters."),
    "err_file": ("ამ ტიპის ფაილს ვერ ატვირთავ.", "That file type isn't allowed."),
    "err_403": ("აქ შესვლის უფლება არ გაქვს.", "You don't have access to this."),
    "err_404": ("ეს აღარ არსებობს, ან ვადა გაუვიდა.", "This is gone, or it never existed."),
    "err_413": ("ფაილი 20 MB-ზე დიდია.", "That file is over 20 MB."),
    "err_csrf": ("გვერდს ვადა გაუვიდა. დაბრუნდი და სცადე თავიდან.",
                 "The page expired. Go back and try again."),
}


def lang():
    return session.get("lang", "ka")


def t(key):
    return TEXT[key][0 if lang() == "ka" else 1]


def init_app(app):
    from .models import KINDS, now

    def ago(when):
        minutes = int((now() - when).total_seconds() // 60)
        if minutes < 1:
            return t("just_now")
        if minutes < 60:
            n, unit = minutes, "m"
        elif minutes < 1440:
            n, unit = minutes // 60, "h"
        else:
            n, unit = minutes // 1440, "d"
        return f"{n} {t(unit)} {t('ago')}"

    app.jinja_env.filters["ago"] = ago

    @app.context_processor
    def inject():
        return {"t": t, "lang": lang(), "KINDS": KINDS}
