import streamlit as st



import time
from google import genai
st.set_page_config(
    page_title="Fazal AI Maths Tutor",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

import http.client
import json
import re
from uuid import UUID


class PSTError(Exception):
    pass


def pst_api(path, body=None, token=None, prefer=None):
    url = str(st.secrets.get("SUPABASE_URL", "")).strip().rstrip("/")
    key = str(st.secrets.get("SUPABASE_KEY", "")).strip()
    if not re.fullmatch(r"https://[a-z0-9]{20}\.supabase\.co", url) or not key.startswith("sb_publishable_"):
        raise PSTError("Check SUPABASE_URL and the publishable SUPABASE_KEY in Streamlit Secrets.")
    headers = {"apikey": key, "Content-Type":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if prefer:
        headers["Prefer"] = prefer
    conn = http.client.HTTPSConnection(url[8:], timeout=15)
    try:
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body), headers)
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status == 429:
            raise PSTError("Too many requests. Wait a few minutes before trying again.")
        if resp.status == 401 and token:
            raise PSTError("Session expired. Sign out and sign in again.")
        if resp.status == 401:
            raise PSTError("Check the project URL and publishable key in Streamlit Secrets.")
        if resp.status >= 300:
            if path.startswith("/auth/v1/token?grant_type=password"):
                raise PSTError("Check your email and password and confirm your email before signing in.")
            if path.endswith("/signup"):
                raise PSTError("Registration failed. Check the email and password or try signing in.")
            raise PSTError(f"Supabase request failed (HTTP {resp.status}). Check the database setup or sign in again.")
        return json.loads(raw) if raw else None
    except (OSError, http.client.HTTPException, ValueError):
        raise PSTError("Could not confirm the Supabase response. Check your connection and project URL.") from None
    finally:
        conn.close()


def pst_clear():
    for k in list(st.session_state):
        if k.startswith("pst_"):
            del st.session_state[k]


def pst_login():
    st.markdown("""<div style="padding:28px;border-radius:18px;background:linear-gradient(115deg,#112548,#106559);color:white">
    <small>FAZAL AI MATHS TUTOR</small><h1 style="color:white">KPK PST Preparation</h1>
    Keep your practice results and revisit missed questions across devices.</div>""",unsafe_allow_html=True)
    st.caption("Five-question demo · AI-generated practice only")
    signin, register = st.tabs(["Sign in", "Create account"])
    with signin, st.form("pst_login", clear_on_submit=True):
        email = st.text_input("Email", key="pst_email").strip()
        password = st.text_input("Password", type="password", key="pst_password")
        if st.form_submit_button("Sign in",type="primary"):
            if not email or not password:
                st.warning("Enter both email and password.")
            else:
                try:
                    data = pst_api("/auth/v1/token?grant_type=password",dict(email=email,password=password))
                    st.session_state.pst_auth = data
                    st.rerun()
                except PSTError as e:
                    st.error(str(e))
    with register, st.form("pst_signup", clear_on_submit=True):
        name = st.text_input("Full name",max_chars=100).strip()
        address = st.text_input("Email address").strip()
        first = st.text_input("New password", type="password",help="Use at least 10 characters.")
        second = st.text_input("Confirm password",type="password")
        if st.form_submit_button("Create account",type="primary"):
            if not name or "@" not in address or len(first)<10 or first!=second:
                st.warning("Enter your name, email and matching passwords of at least 10 characters.")
            else:
                try:
                    pst_api("/auth/v1/signup",dict(email=address,password=first,data={"full_name":name}))
                    st.success("Check your inbox and spam folder for a confirmation link. If already registered, sign in.")
                except PSTError as e:
                    st.error(str(e))


def pst_account():
    state = st.session_state
    auth = state.get("pst_auth")
    if not auth:
        pst_login()
        st.stop()
    if st.sidebar.button("Sign out"):
        try:
            pst_api("/auth/v1/logout?scope=local",{},auth["access_token"])
        except PSTError:
            state["logout_notice"] = True
        pst_clear()
        st.rerun()
    try:
        if auth["expires_at"] <= time.time()+90:
            auth = pst_api("/auth/v1/token?grant_type=refresh_token",{"refresh_token":auth["refresh_token"]})
            if auth["user"]["id"] != state.pst_auth["user"]["id"]:
                raise PSTError("Account changed. Sign out and try again.")
            state.pst_auth = auth
        uid = str(UUID(auth["user"]["id"]))
        token = auth["access_token"]
        if "pst_name" not in state:
            rows = pst_api("/rest/v1/student_profiles?select=full_name&id=eq."+uid,token=token)
            if rows:
                name = rows[0]["full_name"]
            else:
                name = str((auth["user"].get("user_metadata") or {}).get("full_name","")).strip()[:100] or "Student"
                pst_api("/rest/v1/student_profiles",dict(id=uid,full_name=name),token,"return=minimal")
            state.pst_name = name
        st.sidebar.text(state.pst_name)
        if "pst_runs" not in state:
            runs = []
            offset = 0
            while True:
                rows = pst_api("/rest/v1/pst_attempts?select=answers&student_id=eq."+uid+
                    "&test_code=eq.PST_DEMO_V1&order=submitted_at.asc,id.asc&limit=500&offset="+str(offset),token=token)
                if not rows:
                    break
                for row in rows:
                    obj = row["answers"]
                    if isinstance(obj,dict) and obj and all(k in {"0","1","2","3","4"} and
                        (v is None or (type(v) is int and 0<=v<=3)) for k,v in obj.items()):
                        runs.append({int(k):obj[k] for k in sorted(obj)})
                    else:
                        st.warning("An incompatible demo attempt was skipped.")
                offset += len(rows)
                if len(rows)<500:
                    break
            state.pst_runs = runs
        if st.sidebar.button("Reload history"):
            state.pop("pst_runs",None)
            st.rerun()
    except PSTError as e:
        st.error(str(e))
        if st.button("Try again"):
            st.rerun()
        st.stop()
    except (KeyError,TypeError,ValueError):
        st.error("Unexpected account response. Sign out and try again.")
        st.stop()


import csv
import io
import datetime as dt
import unicodedata

PST_FIELDS = "question_id,test_no,sequence_no,agency,paper_date,paper_year,booklet,original_no,subject,question_text,image_ref,option_a,option_b,option_c,option_d,correct_answer,explanation,source_reference,key_reference,permission_reference,source_type,verification_status".split(",")


def pst_parse(raw):
    if len(raw)>5_000_000:
        raise ValueError("Use a CSV of at most 5 MB.")
    data = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if data.fieldnames != PST_FIELDS:
        raise ValueError("Keep the exact template headers and order.")
    def norm(value):
        return " ".join(unicodedata.normalize("NFKC",value).casefold().split())
    seen = set()
    batch = []
    for n,r in enumerate(data,2):
        if n>1501 or None in r or any(v is None or chr(0) in v for v in r.values()):
            raise ValueError(f"Row {n} · Check CSV structure and 1,500-row limit.")
        r = {k:v.strip() for k,v in r.items()}
        missing = [k for k,v in r.items() if not v and k!="image_ref"]
        if missing:
            raise ValueError(f"Row {n} · Missing {', '.join(missing)}")
        try:
            day = dt.date.fromisoformat(r['paper_date'])
            for k in ('test_no','sequence_no','paper_year','original_no'):
                r[k] = int(r[k])
        except ValueError:
            raise ValueError(f"Row {n} · Use YYYY-MM-DD and whole numbers.") from None
        if not (day.isoformat()==r['paper_date'] and 2017<=day.year<=2026 and day.year==r['paper_year']
                and day<=dt.date.today() and 1<=r['test_no']<=15 and 1<=r['sequence_no']<=100 and r['original_no']>0):
            raise ValueError(f"Row {n} · Check paper date, year and numbering.")
        if (r['agency'] not in ('ETEA','NTS') or r['source_type']!='ORIGINAL' or r['verification_status']!='VERIFIED'):
            raise ValueError(f"Row {n} · Only verified original ETEA or NTS questions are accepted.")
        if r['correct_answer'] not in list("ABCD") or len({norm(r['option_'+k]) for k in 'abcd'})!=4:
            raise ValueError(f"Row {n} · Use four distinct options and one answer letter A–D.")
        ids = [('id',r['question_id']),('text',norm(r['question_text'])),('slot',r['test_no'],r['sequence_no']),
               ('source',r['agency'],day,norm(r['booklet']),r['original_no'])]
        for item in ids:
            if item in seen:
                raise ValueError(f"Row {n} · Duplicate {item[0]}.")
            seen.add(item)
        batch.append(r)
    if not batch:
        raise ValueError("Template is empty.")
    return batch


def pst_bank_panel():
    st.header("Original papers · Private intake")
    st.caption("Nothing uploaded here is published. Compare each answer with the matching booklet and final key.")
    st.download_button("Download CSV template", (",".join(PST_FIELDS)+"\r\n").encode("utf-8-sig"),"PST_bank.csv","text/csv")
    f = st.file_uploader("Choose a UTF-8 CSV",type="csv",key="pst_source")
    if not f:
        return
    try:
        raw = f.getvalue()
        rows = pst_parse(raw)
    except (ValueError, csv.Error) as e:
        st.error(str(e))
        return
    st.write(f"{len(rows)} rows passed format checks. These checks cannot verify authenticity or permission.")
    st.dataframe(rows[:10])
    import hashlib
    digest = hashlib.sha256(raw).hexdigest()
    ok = st.checkbox("I checked each original booklet, final key and permission for online reuse.",key="pst_ack_"+digest)
    if st.button("Stage privately",disabled=not ok):
        try:
            count = pst_api("/rest/v1/rpc/pst_stage_v1", {"batch":rows}, st.session_state.pst_auth["access_token"])
            st.success(f"{count} questions staged privately. No tests published.")
        except PSTError as e:
            st.error(str(e))
            st.info("Check for existing IDs, stems or occupied slots before trying again.")


def exam_call(op, paper=0, item=0, val=""):
    return pst_api("/rest/v1/rpc/pst_exam_v1",dict(op=op,paper=paper,item=item,val=val),
                   st.session_state.pst_auth["access_token"])


@st.fragment(run_every=1)
def exam_clock(start,seconds):
    left = max(0,seconds-int(time.monotonic()-start))
    if left==0:
        st.rerun()
    show = st.error if left<=300 else st.warning if left<=600 else st.info
    show(f"Time left  ·  {left//60:02d}:{left%60:02d}   —   Answers save as you select them.")


def exam_page():
    s = st.session_state
    st.markdown('<div style="background:linear-gradient(115deg,#10244b,#116b68);padding:22px;color:white;border-radius:16px"><small>KPK PST &nbsp; / &nbsp; ORIGINAL PAPERS</small><h2 style="color:white;padding:5px 0">Timed practice</h2>100 questions &nbsp; · &nbsp; 60 minutes &nbsp; · &nbsp; 1 mark each</div>',unsafe_allow_html=True)
    def go(n=0,i=1):
        s.pst_exam=n
        s.pst_item=i
        s.pop("pst_confirm",None)
        st.rerun()
    n=s.get("pst_exam",0)
    if not n:
        tests=exam_call("list")
        if all(x["state"]=="Unpublished" for x in tests):
            st.info("No verified sets have been released yet. The five-question demo is available separately.")
        st.caption("No negative marking. Each first score is final. The timer continues after you leave. Submit each test to unlock the next released set.")
        for x in tests:
            j=x["number"]
            state=x["state"]
            a,b,c,d=st.columns([1,2,2,2])
            a.write(f"**{j:02d}**")
            b.write(state)
            c.write("—" if x["score"] is None else f'{x["score"]}/100 · {x["score"]}%')
            action={"Available":"Start test","In Progress":"Resume","Completed":"👁 Review"}.get(state)
            if action and d.button(action,key=f"pst_open_{j}"):
                exam_call("start",j)
                go(j)
        return
    if st.button("← All 15 tests"):
        go()
    pending=s.get("pst_pending")
    if pending and pending[1]!=n:
        s.pop("pst_pending")
        pending=None
    tick=time.monotonic()
    data=exam_call(*pending) if pending else exam_call("view",n)
    s.pop("pst_pending",None)
    ans,flags,qs=data["answers"],data["flags"],data["questions"]
    st.subheader(f"Test {n:02d}")
    if data["finished"]:
        score=data["score"]
        used=int(data["used"])
        st.text(s.pst_name)
        st.success(f"{score}/100 marks · {score}% · Correct {score} · Wrong {len(ans)-score} · Unanswered {100-len(ans)}")
        st.caption(f"Time used {used//60:02d}:{used%60:02d} · Completed {data['finished']} (server time)")
        mode=st.selectbox("Review",["All","Correct","Wrong","Unattempted"])
        for j,row in enumerate(qs,1):
            selected=ans.get(str(j))
            result="Unattempted" if not selected else "Correct" if selected==row["key"] else "Wrong"
            if mode not in ("All",result):
                continue
            with st.expander(f"{j} · {row['subject']} · {result}"):
                st.write(row["q"])
                for letter,opt in zip("ABCD",row["options"]):
                    render=st.success if row["key"]==letter else st.error if selected==letter else st.write
                    render(f"{letter}. {opt}")
                st.write(f"Your answer {selected or '—'} · Key {row['key']}")
                st.write(row["why"])
                st.text(f"{row['source']} · {row['booklet']} · Q{row['original']}")
        return
    exam_clock(tick,int(data["seconds"]))
    i=s.get("pst_item",1)
    row=qs[i-1]
    k=str(i)
    st.caption(f"Answered {len(ans)} · Unanswered {100-len(ans)} · For review {len(flags)}")
    st.write(f"**Question {i} of 100 · {row['subject']}**")
    st.write(row["q"])
    for letter,opt in zip("ABCD",row["options"]):
        if st.button(f"{letter}. {opt}",key=f"pst_opt_{n}_{i}_{letter}",type="primary" if ans.get(k)==letter else "secondary",use_container_width=True):
            s.pst_pending=("answer",n,i,letter)
            go(n,i)
    st.caption("Saved answer · "+ans.get(k,"None"))
    a,b,c,d=st.columns(4)
    if a.button("Previous",disabled=i==1):go(n,i-1)
    if b.button("Next",disabled=i==100):go(n,i+1)
    if c.button("Unmark" if k in flags else "Mark for review"):
        s.pst_pending=("flag",n,i,"no" if k in flags else "yes")
        go(n,i)
    if d.button("Clear answer",disabled=k not in ans):
        s.pst_pending=("answer",n,i,"")
        go(n,i)
    with st.expander("Question navigator · 1–100"):
        st.caption("🔵 Current   🟢 Answered   ⚪ Blank   🟡 Review")
        for start in range(1,101,5):
            for col,j in zip(st.columns(5),range(start,start+5)):
                mark="🔵" if j==i else "🟡" if str(j) in flags else "🟢" if str(j) in ans else "⚪"
                if col.button(f"{mark} {j}",key=f"pst_jump_{n}_{j}"):go(n,j)
    if st.button("Submit test"):
        s.pst_confirm=True
    if s.get("pst_confirm"):
        st.warning(f"{100-len(ans)} unanswered. Your score will be final.")
        if st.button("Confirm submission",type="primary"):
            exam_call("submit",n)
            go(n)
        if st.button("Keep working"):go(n,i)


def pst_demo():
    bank = [
        ("Maths", "What is 15% of 200?", ["15","20","30","45"], 2, "0.15 × 200 = 30."),
        ("English", "Choose the plural of child.", ["Children","Childs","Childes","Child"], 0, "Child has the irregular plural children."),
        ("Science", "Which organ pumps blood around the body?", ["Liver","Heart","Lung","Kidney"], 1, "The heart contracts to circulate blood."),
        ("Urdu", "لفظ روشن کا متضاد کیا ہے؟", ["صاف","سفید","چمکدار","تاریک"], 3, "روشن کا متضاد تاریک ہے۔"),
        ("Pedagogy", "Which activity checks understanding during a lesson?", ["Annual exam","Attendance count","A quick quiz with feedback","Final grade"], 2, "A quick quiz helps the teacher adjust the lesson immediately."),
    ]
    pages = ["PST Dashboard", "Past Papers", "Practice Tests", "My Results",
             "Review Previous Tests", "Practice My Mistakes", "Performance Analytics"]
    page = st.sidebar.radio("PST menu", pages, key="pst_page")
    runs = st.session_state.setdefault("pst_runs", [])
    total = sum(map(len, runs))
    correct = sum(a == bank[i][3] for run in runs for i,a in run.items())
    latest = {i:a for run in runs for i,a in run.items()}
    missed = sum(a != bank[i][3] for i,a in latest.items())
    accuracy = f"{100*correct/total:g}%" if total else "—"
    if total:
        accuracy = f"{round(100*correct/total,1):g}%"
    st.markdown("""
    <style>
    .block-container{max-width:1100px;padding-top:4.5rem}
    .pst-top{background:radial-gradient(circle at 95% 120%,#177e85,transparent 48%),#112548;color:white;padding:clamp(18px,4vw,36px);border-radius:18px}
    .pst-top small{color:#99f6e4;font-weight:700;letter-spacing:1.4px}
    .pst-top h1{font-size:clamp(24px,4vw,36px);color:white;padding:10px 0}
    .pst-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:6px 0}
    .pst-stat{padding:16px;border-radius:14px;background:#edf4ff;color:#164788;font-size:14px}
    .pst-stat:nth-child(2){background:#e1f7f0;color:#076653}
    .pst-stat:nth-child(3){background:#f2efff;color:#5235a1}
    .pst-stat:nth-child(4){background:#fff3dc;color:#884700}
    .pst-stat strong{display:block;font-size:26px;margin-top:6px}
    .pst-row{margin:0 0 16px}.pst-row b{float:right}
    .pst-track{background:#dae4ef;height:9px;border-radius:8px;margin-top:7px}
    .pst-track div{height:100%;background:#0a9384;border-radius:8px}
    .stButton button[kind=primary]{background:#106559;border-color:#106559;color:white}
    @media(max-width:720px){.pst-stats{grid-template-columns:1fr 1fr}.pst-stat{padding:12px}}
    </style>""",unsafe_allow_html=True)
    st.markdown(f"""<div class="pst-top"><small>KPK PST PREPARATION · DEMO</small>
    <h1>{page}</h1>AI-generated practice questions only. No official exam papers.</div>""",unsafe_allow_html=True)
    st.caption("Signed in · Results are saved to your account. After refreshing, sign in again.")
    if page in (pages[0], pages[3], pages[6]):
        stats = [("Attempts",len(runs)),("Overall accuracy",accuracy),("Correct / total",f"{correct} / {total}"),("To retry",missed if runs else "—")]
        cards = "".join(f'<div class="pst-stat">{label}<strong>{value}</strong></div>' for label,value in stats)
        st.markdown(f'<div class="pst-stats">{cards}</div>',unsafe_allow_html=True)
        st.caption("Accuracy counts all attempts, including retries and blanks. To retry counts only your latest missed answers.")
    def subject_chart():
        st.subheader("Accuracy by subject")
        rows = []
        for i,(subject,*_) in enumerate(bank):
            values = [run[i] == bank[i][3] for run in runs if i in run]
            if values:
                pct = round(100*sum(values)/len(values),1)
                rows.append(f'<div class="pst-row"><b>{pct:g}%</b>{subject} · {sum(values)}/{len(values)}<div class="pst-track"><div style="width:{pct}%"></div></div></div>')
        st.markdown("".join(rows),unsafe_allow_html=True)
    def navigate(dest):
        st.session_state.pst_page = dest
    def score(run):
        return sum(a == bank[i][3] for i,a in run.items())
    if page == pages[0]:
        st.subheader("Your next step")
        if missed:
            st.write(f"Revisit {missed} missed question(s) or start a fresh five-question test.")
        elif runs:
            st.success("All caught up. Your latest answer to each question is correct.")
        else:
            st.write("Start with five questions across five subjects. Take as long as you need.")
        a,b = st.columns(2)
        a.button("Open practice test", type="primary", on_click=navigate, args=(pages[2],))
        if missed:
            b.button("Practice my mistakes", on_click=navigate, args=(pages[5],))
        elif runs:
            b.button("Review answers", on_click=navigate, args=(pages[4],))
        if runs:
            subject_chart()
        else:
            st.caption("1 mark per correct answer · No negative marking")
    elif page == pages[1]:
        year = st.selectbox("Paper year", range(2026,2016,-1))
        st.info(f"No verified papers have been added for {year}.")
    elif page in (pages[2], pages[5]):
        ids = list(range(len(bank)))
        if page == pages[5]:
            latest = {}
            for run in runs:
                latest.update(run)
            ids = [i for i in latest if latest[i] != bank[i][3]]
            if not ids:
                st.info("All caught up. No mistakes left to practise." if runs else "Try the demo under Practice Tests.")
                return
        st.write(f"Untimed demo · {len(ids)} questions · Blank answers earn 0 marks.")
        answers = {}
        with st.form(f"demo-{page}-{len(runs)}"):
            for n,i in enumerate(ids,1):
                subject,q,opts,_,_ = bank[i]
                choice = st.radio(f"{n}. {subject} · {q}", opts, index=None, key=f"{page}-{len(runs)}-{i}")
                answers[i] = opts.index(choice) if choice is not None else None
            if st.form_submit_button("Submit demo", type="primary"):
                try:
                    pst_api("/rest/v1/pst_attempts", {
                        "attempt_type":"mistakes" if page==pages[5] else "practice",
                        "answers":answers}, st.session_state.pst_auth["access_token"], "return=minimal")
                except PSTError as e:
                    st.error(str(e))
                    st.warning("Save unconfirmed. Reload history before submitting again.")
                    return
                runs.append(answers)
                st.session_state.pst_submitted = True
                st.rerun()
    elif not runs:
        st.info("Submit a demo test to see your results here.")
    elif page == pages[3]:
        for n,run in reversed(list(enumerate(runs,1))):
            st.write(f"Attempt {n} · {score(run)}/{len(run)} · Skipped {list(run.values()).count(None)}")
        st.button("Review answers", on_click=navigate, args=(pages[4],))
    elif page == pages[4]:
        num = st.selectbox("Attempt", range(len(runs),0,-1))
        for i,a in runs[num-1].items():
            subject,q,opts,right,why = bank[i]
            with st.container(border=True):
                st.write(q)
                st.write("Your answer", opts[a] if a is not None else "Skipped")
                st.write("Correct answer", opts[right])
                st.caption(why)
    else:
        subject_chart()


if st.sidebar.radio("Section", ["AI Maths Tutor", "KPK PST Preparation"]) == "KPK PST Preparation":
    if st.session_state.pop("logout_notice",False):
        st.warning("Signed out locally. Server sign-out could not be confirmed.")
    pst_account()
    if st.session_state.pop("pst_submitted", False):
        st.session_state.pst_page = "My Results"
    if "pst_admin" not in st.session_state:
        try:
            st.session_state.pst_admin = pst_api("/rest/v1/rpc/pst_bank_admin",{},st.session_state.pst_auth["access_token"]) is True
        except PSTError:
            st.session_state.pst_admin = False
    if st.session_state.pst_admin and st.sidebar.checkbox("Question bank admin", key="pst_open_bank"):
        pst_bank_panel()
        st.divider()
        st.subheader("Release a complete test")
        release_no = st.selectbox("Test number",range(1,16))
        if st.checkbox("I reviewed all 100 text questions, final keys and online permissions. Release this set to eligible students.",key=f"pst_release_{release_no}"):
            if st.button("Publish verified set"):
                try:
                    exam_call("release",release_no)
                    st.success("Set released.")
                except PSTError as e:
                    st.error(str(e))
                    st.caption("Requires 100 verified text questions without image references.")
        st.stop()
    if st.sidebar.radio("Practice mode",["Five-question demo","Timed tests · 15 sets"],key="pst_mode")=="Timed tests · 15 sets":
        try:
            exam_page()
        except PSTError as e:
            st.error(str(e))
            st.warning("Action unconfirmed. Retry to check server state. Any active timer continues.")
            if st.button("Retry"):st.rerun()
            if st.button("Return to test list"):
                st.session_state.pop("pst_pending",None)
                st.session_state.pst_exam=0
                st.rerun()
    else:
        pst_demo()
    st.stop()

client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
st.markdown("""
<style>

/* Mobile responsive design */
@media screen and (max-width: 768px) {

    .block-container {
        max-width: 100% !important;
        padding: 1rem 0.8rem 6rem 0.8rem !important;
    }

    .hero {
        padding: 24px 18px !important;
        border-radius: 18px !important;
        text-align: center;
    }

    .hero-title {
        font-size: 28px !important;
        line-height: 1.2 !important;
        width: 100% !important;
    }

    .animated-statement {
        width: 100% !important;
        white-space: normal !important;
        font-size: 14px !important;
        line-height: 1.5 !important;
        border-right: none !important;
        animation: mobileFade 1.5s ease !important;
    }

    @keyframes mobileFade {
        from {
            opacity: 0;
            transform: translateY(15px);
        }
        to {
            opacity: 1;
            transform: translateY(0);
        }
    }

    .math-symbol {
        font-size: 22px !important;
        opacity: 0.12 !important;
    }

    .status-box {
        padding: 13px !important;
        font-size: 13px !important;
        margin: 16px 0 !important;
    }

    /* Put every feature card on its own row */
    [data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-direction: column !important;
        gap: 15px !important;
    }

    [data-testid="column"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }

    .feature-card {
        width: 100% !important;
        min-height: 155px !important;
        box-sizing: border-box !important;
        margin-bottom: 5px !important;
        padding: 20px !important;
    }

    .feature-card h3 {
        font-size: 21px !important;
    }

    .feature-card p {
        font-size: 14px !important;
        line-height: 1.5 !important;
    }

    .feature-icon {
        font-size: 34px !important;
    }

    .chat-heading {
        font-size: 21px !important;
        margin-top: 18px !important;
    }

    [data-testid="stChatMessage"] {
        font-size: 15px !important;
        padding: 10px !important;
    }

    [data-testid="stChatInput"] {
        width: 100% !important;
    }
}
.hero-title::before,
.hero-title::after {
    content: none !important;
    display: none !important;
}
</style>
""", unsafe_allow_html=True)
st.markdown("""
<style>
/* Make all chat text clear and bright */
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li,
[data-testid="stChatMessage"] h1,
[data-testid="stChatMessage"] h2,
[data-testid="stChatMessage"] h3,
[data-testid="stChatMessage"] h4,
[data-testid="stChatMessage"] strong,
[data-testid="stChatMessage"] em,
[data-testid="stChatMessage"] span {
    color: #ffffff !important;
}

[data-testid="stChatMessage"] {
    font-size: 17px !important;
    line-height: 1.7 !important;
}

[data-testid="stChatMessage"] strong {
    color: #67e8f9 !important;
}

[data-testid="stChatMessage"] .katex {
    color: #fef08a !important;
}

[data-testid="stChatMessage"] code {
    color: #fef08a !important;
    background: #0f172a !important;
    padding: 3px 7px;
    border-radius: 6px;
}
</style>
""", unsafe_allow_html=True)
st.markdown("""
<style>

/* Complete dark animated background */
.stApp {
    color: white;
    background:
        radial-gradient(circle at 15% 20%, #123b75 0%, transparent 30%),
        radial-gradient(circle at 85% 25%, #581c87 0%, transparent 32%),
        radial-gradient(circle at 70% 85%, #075985 0%, transparent 30%),
        linear-gradient(-45deg, #020617, #071a3d, #172554, #0f172a);
    background-size: 180% 180%;
    animation: backgroundMove 12s ease infinite;
}

@keyframes backgroundMove {
    0% { background-position: 0% 50%; }
    50% { background-position: 100% 50%; }
    100% { background-position: 0% 50%; }
}

.block-container {
    max-width: 1150px;
    padding-top: 1.3rem;
}

/* Animated glowing hero */
.hero {
    position: relative;
    overflow: hidden;
    padding: 42px;
    border-radius: 28px;
    background: linear-gradient(
        120deg,
        rgba(29, 78, 216, 0.95),
        rgba(88, 28, 135, 0.95),
        rgba(8, 145, 178, 0.95)
    );
    background-size: 300% 300%;
    animation: heroColors 7s ease infinite, heroEntry 1s ease;
    box-shadow:
        0 0 30px rgba(59, 130, 246, 0.35),
        0 0 70px rgba(139, 92, 246, 0.22);
    border: 1px solid rgba(125, 211, 252, 0.45);
}

@keyframes heroColors {
    0% { background-position: 0% 50%; }
    50% { background-position: 100% 50%; }
    100% { background-position: 0% 50%; }
}

@keyframes heroEntry {
    from {
        opacity: 0;
        transform: scale(0.90);
    }
    to {
        opacity: 1;
        transform: scale(1);
    }
}

/* Animated title */
.hero-title {
    font-size: 46px;
    font-weight: 800;
    margin: 0;
    width: fit-content;
    background: linear-gradient(90deg, #ffffff, #67e8f9, #c4b5fd, #ffffff);
    background-size: 250%;
    color: transparent;
    background-clip: text;
    -webkit-background-clip: text;
    animation: titleShine 4s linear infinite, titleFloat 3s ease-in-out infinite;
}

@keyframes titleShine {
    from { background-position: 0%; }
    to { background-position: 250%; }
}

@keyframes titleFloat {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-7px); }
}

/* Animated statement */
.animated-statement {
    margin-top: 17px;
    font-size: 19px;
    font-weight: 500;
    color: #e0f2fe;
    overflow: hidden;
    white-space: nowrap;
    width: 0;
    border-right: 3px solid #67e8f9;
    animation:
        typing 5s steps(65, end) forwards,
        cursorBlink 0.7s infinite;
}

@keyframes typing {
    from { width: 0; }
    to { width: 78%; }
}

@keyframes cursorBlink {
    50% { border-color: transparent; }
}

/* Floating mathematics symbols */
.math-symbol {
    position: absolute;
    font-weight: bold;
    color: rgba(255,255,255,0.20);
    animation: symbolMovement 5s ease-in-out infinite;
}

.symbol1 {
    top: 18px;
    right: 50px;
    font-size: 43px;
}

.symbol2 {
    bottom: 15px;
    right: 150px;
    font-size: 35px;
    animation-delay: 1s;
}

.symbol3 {
    top: 18px;
    right: 260px;
    font-size: 37px;
    animation-delay: 2s;
}

.symbol4 {
    bottom: 15px;
    right: 340px;
    font-size: 33px;
    animation-delay: 3s;
}

@keyframes symbolMovement {
    0%, 100% {
        transform: translateY(0) rotate(0deg) scale(1);
    }
    50% {
        transform: translateY(-18px) rotate(15deg) scale(1.2);
    }
}

/* AI status */
.status-box {
    padding: 16px 21px;
    margin: 24px 0;
    border-radius: 16px;
    color: #cffafe;
    background: linear-gradient(
        90deg,
        rgba(6, 78, 59, 0.85),
        rgba(8, 145, 178, 0.70),
        rgba(30, 64, 175, 0.75)
    );
    background-size: 250%;
    border: 1px solid #22d3ee;
    animation: statusColors 5s linear infinite;
    box-shadow: 0 0 24px rgba(34, 211, 238, 0.20);
}

@keyframes statusColors {
    from { background-position: 0%; }
    to { background-position: 250%; }
}

.pulse {
    display: inline-block;
    width: 12px;
    height: 12px;
    margin-right: 10px;
    border-radius: 50%;
    background: #22c55e;
    animation: pulseEffect 1.4s infinite;
}

@keyframes pulseEffect {
    0% { box-shadow: 0 0 0 0 rgba(34,197,94,0.9); }
    70% { box-shadow: 0 0 0 13px rgba(34,197,94,0); }
    100% { box-shadow: 0 0 0 0 rgba(34,197,94,0); }
}

/* Colourful feature cards */
.feature-card {
    position: relative;
    overflow: hidden;
    min-height: 190px;
    padding: 25px;
    color: white;
    border-radius: 24px;
    border: 1px solid rgba(255,255,255,0.25);
    transition: 0.4s;
}

.card-one {
    background: linear-gradient(145deg, #1e3a8a, #0369a1, #0891b2);
    animation: cardOneMove 4s ease-in-out infinite;
    box-shadow: 0 15px 35px rgba(8,145,178,0.25);
}

.card-two {
    background: linear-gradient(145deg, #312e81, #6d28d9, #9333ea);
    animation: cardTwoMove 4.5s ease-in-out infinite;
    box-shadow: 0 15px 35px rgba(147,51,234,0.25);
}

.card-three {
    background: linear-gradient(145deg, #064e3b, #047857, #0891b2);
    animation: cardThreeMove 5s ease-in-out infinite;
    box-shadow: 0 15px 35px rgba(16,185,129,0.23);
}

@keyframes cardOneMove {
    0%, 100% { transform: translateY(0) rotate(0); }
    50% { transform: translateY(-10px) rotate(-1deg); }
}

@keyframes cardTwoMove {
    0%, 100% { transform: scale(1); }
    50% { transform: scale(1.035); }
}

@keyframes cardThreeMove {
    0%, 100% { transform: translateY(0) rotate(0); }
    50% { transform: translateY(-10px) rotate(1deg); }
}

.feature-card:hover {
    transform: translateY(-14px) scale(1.05);
    border-color: #ffffff;
    filter: brightness(1.15);
}

.feature-card h3 {
    color: white;
    font-size: 24px;
    margin: 9px 0;
}

.feature-card p {
    color: #e0f2fe;
    line-height: 1.6;
}

.feature-icon {
    display: inline-block;
    font-size: 43px;
    animation: iconMovement 2s ease-in-out infinite;
}

@keyframes iconMovement {
    0%, 100% { transform: scale(1) rotate(-5deg); }
    50% { transform: scale(1.25) rotate(8deg); }
}

/* Moving shine over cards */
.feature-card::after {
    content: "";
    position: absolute;
    top: -100%;
    left: -70%;
    width: 50%;
    height: 300%;
    background: rgba(255,255,255,0.13);
    transform: rotate(30deg);
    animation: cardShine 4s infinite;
}

@keyframes cardShine {
    0% { left: -70%; }
    60%, 100% { left: 140%; }
}

/* Sidebar */
[data-testid="stSidebar"] {
    background:
        linear-gradient(180deg, #020617, #0f2862, #312e81);
    border-right: 1px solid rgba(96,165,250,0.35);
}

[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span {
    color: white;
}

[data-testid="stSidebar"] .stButton button {
    color: #e0f2fe;
    background: linear-gradient(
        90deg,
        rgba(30,64,175,0.60),
        rgba(88,28,135,0.55)
    );
    border: 1px solid rgba(125,211,252,0.45);
    transition: 0.3s;
}

[data-testid="stSidebar"] .stButton button:hover {
    color: white;
    background: linear-gradient(90deg, #2563eb, #7c3aed);
    transform: translateX(8px) scale(1.03);
    box-shadow: 0 0 18px rgba(96,165,250,0.45);
}

/* Chat heading */
.chat-heading {
    color: white;
    font-size: 27px;
    margin-top: 24px;
    text-shadow: 0 0 16px rgba(56,189,248,0.40);
}

/* Chat messages */
.stChatMessage {
    color: white;
    border-radius: 19px;
    background: linear-gradient(
        120deg,
        rgba(15, 23, 42, 0.92),
        rgba(30, 58, 138, 0.72)
    );
    border: 1px solid rgba(96,165,250,0.45);
    animation: messageEntry 0.6s ease;
}

@keyframes messageEntry {
    from {
        opacity: 0;
        transform: translateX(-25px);
    }
    to {
        opacity: 1;
        transform: translateX(0);
    }
}

/* Dark chat input */
[data-testid="stChatInput"] {
    background: linear-gradient(90deg, #0f172a, #172554);
    border: 1px solid #3b82f6;
    border-radius: 17px;
}

[data-testid="stChatInput"] textarea {
    color: white !important;
}
/* Question input text */
[data-testid="stChatInput"] textarea {
    color: #000000 !important;
    caret-color: #000000 !important;
}

[data-testid="stChatInput"] textarea::placeholder {
    color: #475569 !important;
    opacity: 1 !important;
}
/* ===== PREMIUM DARK FLOATING THEME ===== */

.stApp {
    background:
        radial-gradient(circle at 15% 20%, rgba(0, 174, 255, 0.18), transparent 28%),
        radial-gradient(circle at 85% 30%, rgba(128, 45, 255, 0.20), transparent 30%),
        linear-gradient(135deg, #020817 0%, #071a3d 48%, #090525 100%) !important;
    background-attachment: fixed !important;
}

[data-testid="stHeader"] {
    background: rgba(2, 8, 23, 0.96) !important;
    border-bottom: 1px solid rgba(63, 210, 255, 0.20);
}

[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #020817 0%, #071738 55%, #12073b 100%) !important;
    border-right: 1px solid rgba(59, 215, 255, 0.30);
    box-shadow: 10px 0 35px rgba(0, 0, 0, 0.35);
}

/* Floating hero */
.hero {
    background: linear-gradient(
        135deg,
        rgba(10, 35, 90, 0.96),
        rgba(48, 25, 130, 0.92)
    ) !important;
    border: 1px solid rgba(80, 220, 255, 0.55) !important;
    box-shadow:
        0 20px 55px rgba(0, 0, 0, 0.45),
        0 0 35px rgba(54, 194, 255, 0.18) !important;
    animation: heroFloat 5s ease-in-out infinite !important;
    transition: all 0.35s ease !important;
}

.hero:hover {
    transform: translateY(-8px) scale(1.01) !important;
    box-shadow:
        0 28px 70px rgba(0, 0, 0, 0.55),
        0 0 45px rgba(77, 218, 255, 0.38) !important;
}

/* Floating feature cards */
.feature-card {
    border: 1px solid rgba(111, 225, 255, 0.45) !important;
    box-shadow:
        0 18px 38px rgba(0, 0, 0, 0.42),
        inset 0 1px 0 rgba(255, 255, 255, 0.16) !important;
    animation: cardFloat 4.5s ease-in-out infinite !important;
    transition:
        transform 0.35s ease,
        box-shadow 0.35s ease,
        filter 0.35s ease !important;
}

.feature-card:nth-child(2) {
    animation-delay: 0.6s !important;
}

.feature-card:nth-child(3) {
    animation-delay: 1.2s !important;
}

.feature-card:hover {
    transform: translateY(-15px) scale(1.035) !important;
    filter: brightness(1.16) saturate(1.12) !important;
    box-shadow:
        0 28px 65px rgba(0, 0, 0, 0.55),
        0 0 35px rgba(79, 222, 255, 0.50) !important;
}

/* Chat messages floating glass effect */
[data-testid="stChatMessage"] {
    background: linear-gradient(
        135deg,
        rgba(7, 27, 69, 0.92),
        rgba(33, 32, 105, 0.88)
    ) !important;
    border: 1px solid rgba(72, 198, 255, 0.38) !important;
    border-radius: 20px !important;
    box-shadow: 0 14px 35px rgba(0, 0, 0, 0.35) !important;
    transition: transform 0.3s ease, box-shadow 0.3s ease !important;
}

[data-testid="stChatMessage"]:hover {
    transform: translateY(-5px) !important;
    box-shadow:
        0 20px 45px rgba(0, 0, 0, 0.48),
        0 0 24px rgba(64, 205, 255, 0.24) !important;
}

/* Interactive buttons */
.stButton > button {
    background: linear-gradient(135deg, #075bd8, #5421b8) !important;
    color: white !important;
    border: 1px solid rgba(100, 224, 255, 0.65) !important;
    border-radius: 12px !important;
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.32) !important;
    transition: all 0.28s ease !important;
}

.stButton > button:hover {
    transform: translateY(-5px) scale(1.04) !important;
    background: linear-gradient(135deg, #008cff, #7a24e8) !important;
    box-shadow:
        0 15px 32px rgba(0, 0, 0, 0.48),
        0 0 22px rgba(62, 213, 255, 0.55) !important;
}

/* Glowing question input */
[data-testid="stChatInput"] {
    background: rgba(4, 16, 44, 0.97) !important;
    border: 1px solid rgba(72, 211, 255, 0.70) !important;
    border-radius: 18px !important;
    box-shadow:
        0 12px 35px rgba(0, 0, 0, 0.48),
        0 0 24px rgba(61, 204, 255, 0.20) !important;
}

/* Floating animations */
@keyframes heroFloat {
    0%, 100% {
        transform: translateY(0);
    }
    50% {
        transform: translateY(-8px);
    }
}

@keyframes cardFloat {
    0%, 100% {
        transform: translateY(0);
    }
    50% {
        transform: translateY(-10px);
    }
}
/* Animated glowing profile circle */
.hero-title img {
    border: 3px solid #67e8f9 !important;
    border-radius: 50% !important;
    animation: profileGlow 2.2s ease-in-out infinite !important;
}

@keyframes profileGlow {
    0%, 100% {
        transform: scale(1);
        border-color: #67e8f9;
        box-shadow:
            0 0 8px #22d3ee,
            0 0 18px rgba(34, 211, 238, 0.55),
            0 0 28px rgba(124, 58, 237, 0.30);
    }

    50% {
        transform: scale(1.06);
        border-color: #c084fc;
        box-shadow:
            0 0 15px #22d3ee,
            0 0 35px rgba(34, 211, 238, 0.90),
            0 0 58px rgba(168, 85, 247, 0.75);
    }
}
/* Floating mathematics symbols */
.stApp::before,
.stApp::after {
    position: fixed;
    pointer-events: none;
    z-index: 0;
    color: rgba(103, 232, 249, 0.16);
    text-shadow: 0 0 18px rgba(34, 211, 238, 0.45);
    font-weight: bold;
}

.stApp::before {
    content: "π   ∑   √x   ∞";
    top: 18%;
    left: 24%;
    font-size: 42px;
    word-spacing: 150px;
    animation: mathFloatOne 12s ease-in-out infinite;
}

.stApp::after {
    content: "x²   ∫   Δ   a²+b²=c²";
    top: 65%;
    left: 35%;
    font-size: 30px;
    word-spacing: 120px;
    color: rgba(192, 132, 252, 0.14);
    text-shadow: 0 0 18px rgba(168, 85, 247, 0.45);
    animation: mathFloatTwo 15s ease-in-out infinite;
}

[data-testid="stAppViewContainer"] .main {
    position: relative;
    z-index: 1;
}

@keyframes mathFloatOne {
    0%, 100% {
        transform: translate(0, 0) rotate(0deg);
        opacity: 0.25;
    }
    50% {
        transform: translate(35px, -28px) rotate(5deg);
        opacity: 0.65;
    }
}

@keyframes mathFloatTwo {
    0%, 100% {
        transform: translate(0, 0) rotate(0deg);
        opacity: 0.20;
    }
    50% {
        transform: translate(-40px, 30px) rotate(-4deg);
        opacity: 0.55;
    }
}
/* Animated gradient title */
.hero-title .hero-title {
    background: linear-gradient(
        90deg,
        #67e8f9,
        #ffffff,
        #60a5fa,
        #c084fc,
        #67e8f9
    ) !important;
    background-size: 300% 100% !important;
    -webkit-background-clip: text !important;
    background-clip: text !important;
    -webkit-text-fill-color: transparent !important;
    color: transparent !important;
    animation: titleLight 4s linear infinite !important;
    filter: drop-shadow(0 0 10px rgba(103, 232, 249, 0.45));
}

@keyframes titleLight {
    0% {
        background-position: 0% 50%;
    }
    100% {
        background-position: 300% 50%;
    }
}
/* 3D interactive card tilt */
.feature-card {
    transform-style: preserve-3d !important;
    perspective: 1000px !important;
    cursor: pointer !important;
}

.feature-card:hover {
    transform:
        perspective(1000px)
        rotateX(-5deg)
        rotateY(6deg)
        translateY(-16px)
        scale(1.035) !important;
}

.feature-card:hover h3,
.feature-card:hover p,
.feature-card:hover .card-icon {
    transform: translateZ(28px) !important;
    transition: transform 0.35s ease !important;
}
</style>
""", unsafe_allow_html=True)

if "messages" not in st.session_state:
    st.session_state.messages = []

if "mode" not in st.session_state:
    st.session_state.mode = "General Tutor"

with st.sidebar:
    st.title("🎓 Fazal AI")
    st.caption("Intelligent Mathematics Assistant")
    st.divider()

    if st.button("💬 New Chat"):
        st.session_state.messages = []
        st.rerun()

    if st.button("👦 Explain Like a Kid"):
        st.session_state.mode = "Explain Like a Kid"

    if st.button("📝 Practice Questions"):
        st.session_state.mode = "Practice Questions"

    if st.button("✅ Check My Answer"):
        st.session_state.mode = "Check My Answer"

    st.divider()
    st.write("🟢 AI Tutor: Ready")
    st.write("📚 Subject: Mathematics")
    st.write("🌐 Available Online")
import base64

with open("fazal_profile.jpg.jpeg", "rb") as image_file:
    profile_image = base64.b64encode(image_file.read()).decode()
st.markdown(
    '<div class="hero">'
    '<span class="math-symbol symbol1">π</span>'
f'<div class="hero-title" style="display:flex;align-items:center;gap:16px;"><img src="data:image/jpeg;base64,{profile_image}" style="width:80px;height:80px;border-radius:50%;object-fit:cover;border:3px solid #67e8f9;box-shadow:0 0 22px rgba(103,232,249,0.7);flex-shrink:0;">Fazal AI Maths Tutor</div>'    '<span class="math-symbol symbol3">Σ</span>'
    '<span class="math-symbol symbol4">∞</span>'
    
    '<div class="animated-statement">'
    'Your intelligent partner for learning mathematics step by step.'
    '</div>'
    '</div>',
    unsafe_allow_html=True
)

st.markdown(
    f"""
    <div class="status-box">
        <span class="pulse"></span>
        AI is active — Current learning mode:
        <b>{st.session_state.mode}</b>
    </div>
    """,
    unsafe_allow_html=True
)

col1, col2, col3 = st.columns(3)

with col1:
    st.markdown("""
    <div class="feature-card card-one">
        <span class="feature-icon">👦</span>
        <h3>Explain Simply</h3>
        <p>Learn difficult mathematics with simple language and clear steps.</p>
    </div>
    """, unsafe_allow_html=True)

with col2:
    st.markdown("""
    <div class="feature-card card-two">
        <span class="feature-icon">📝</span>
        <h3>Smart Practice</h3>
        <p>Generate personalised practice questions for every mathematics topic.</p>
    </div>
    """, unsafe_allow_html=True)

with col3:
    st.markdown("""
    <div class="feature-card card-three">
        <span class="feature-icon">✅</span>
        <h3>Check Answers</h3>
        <p>Submit your solution and receive immediate, helpful feedback.</p>
    </div>
    """, unsafe_allow_html=True)

st.markdown(
    '<div class="chat-heading">💬 Ask Your Mathematics Question</div>',
    unsafe_allow_html=True
)

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

quick_question = None
col1, col2, col3 = st.columns(3)

with col1:
    if st.button("🧮 Solve Equation", use_container_width=True):
        quick_question = "Solve 3x + 5 = 20 step by step."

with col2:
    if st.button("👦 Explain Simply", use_container_width=True):
        quick_question = "Explain fractions in very simple words."

with col3:
    if st.button("📝 Create Quiz", use_container_width=True):
        quick_question = "Create five mathematics practice questions."

typed_question = st.chat_input("Example: Solve 2x + 5 = 15")
question = typed_question or quick_question

if question:
    st.session_state.messages.append({
        "role": "user",
        "content": question
    })

    with st.chat_message("user"):
        st.markdown(question)
    conversation_context = "\n".join(
        f"{message['role']}: {message['content']}"
        for message in st.session_state.messages[-8:]
    )
    tutor_prompt = f"""
You are Fazal AI Maths Tutor, a friendly and accurate mathematics teacher.

Current learning mode: {st.session_state.mode}
Previous conversation:
{conversation_context}

Follow-up instructions:
- Use the previous conversation to understand follow-up questions.
- If the student is confused, identify the exact confusing step.
- Explain that step again using simpler words and a clear sequence.
- Give a small example when helpful.
- Do not repeat the complete answer unless the student requests it.

Student's question:
{question}

Instructions:
- Answer only educational and mathematics-related questions.
- Explain the solution step by step.
- Use simple and clear English.
- Show formulas neatly.
- Check calculations carefully.
- If the mode is "Explain Like a Kid", use very easy language and a simple example.
- If the mode is "Practice Questions", create five practice questions and provide answers separately.
- If the mode is "Check My Answer", check the student's working and politely explain any mistake.
- Do not give an unnecessarily long answer.
"""

    with st.chat_message("assistant"):
        with st.spinner("Fazal AI is solving your question..."):
            try:
                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=tutor_prompt
                )

                answer = response.text

            except Exception as error:
                error_text = str(error)
                         
                if "429" in error_text or "RESOURCE_EXHAUSTED" in error_text:
                    answer = (
                        "⏳ The free AI service is currently busy. "
                        "Please wait 30 seconds and try again."
                    )
                else:
                    answer = (
                        "⚠️ The AI service is temporarily unavailable. "
                        "Please try again shortly."
                    )  

        st.markdown(answer)
       
    st.session_state.messages.append({
        "role": "assistant",
        "content": answer
    })