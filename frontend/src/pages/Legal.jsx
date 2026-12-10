// Terms, Privacy and Refunds. Company name and support email come from the COMPANY_NAME / SUPPORT_EMAIL settings.
import { href } from "../router.js";

const UPDATED = "December 9, 2026";

function Page({ title, children, site }) {
  const contact = site?.support_email;
  return (
    <div className="shell">
      <header className="topbar">
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <div className="row"><a className="btn ghost sm" href={href("/app")}>Open EduAgent</a></div>
      </header>
      <main className="page legal">
        <h1>{title}</h1>
        <p className="muted small">Last updated {UPDATED}</p>
        {children}
        <h3>Contact</h3>
        <p>Questions? {contact ? <>Email <a href={`mailto:${contact}`}>{contact}</a>.</> : "Use the Feedback button inside the app."}</p>
        <LegalLinks />
      </main>
    </div>
  );
}

export function LegalLinks({ site }) {
  return (
    <p className="legal-links small muted">
      <a href={href("/terms")}>Terms</a> · <a href={href("/privacy")}>Privacy</a> · <a href={href("/refunds")}>Refunds</a>
      {site?.support_email && <> · <a href={`mailto:${site.support_email}`}>{site.support_email}</a></>}
    </p>
  );
}

export function Terms({ site }) {
  const co = site?.company || "EduAgent";
  return (
    <Page title="Terms of Service" site={site}>
      <p>These terms are an agreement between you and {co} ("we") for using EduAgent, a study tutor that teaches from
        the material you add. By creating an account you agree to them.</p>
      <h3>Who can use EduAgent</h3>
      <p>You must be at least 13 years old. If you're under 18, you need a parent or guardian's permission, and they
        agree to these terms for you.</p>
      <h3>Your account</h3>
      <p>Keep your password private. You're responsible for what happens under your account. Tell us if you think
        someone else has used it.</p>
      <h3>Your material</h3>
      <p>You keep ownership of the notes, documents, photos and links you add. You give us permission to store and
        process them only to run EduAgent for you (for example, to build your lessons and quizzes). Only add material
        you have the right to use. Don't upload anything illegal, harmful or someone else's private information.</p>
      <h3>AI teaching</h3>
      <p>Paid plans and free trial lessons use AI to explain topics. AI can make mistakes: check important facts against
        your course material, and don't rely on EduAgent for medical, legal or financial decisions. The Free plan
        teaches only from your own documents and doesn't use AI.</p>
      <h3>Plans and payments</h3>
      <p>Paid plans renew automatically every month or year until you cancel. Each plan includes a monthly AI allowance
        shown on the Plans page. When it runs out, AI features pause until it resets; your notes and progress stay.
        Prices can change; we'll tell you before a change affects your next renewal. See the <a href={href("/refunds")}>Refund Policy</a>.</p>
      <h3>Fair use</h3>
      <p>Don't try to break, overload, scrape or resell the service, or share an account to get around plan limits.
        We may suspend accounts that do.</p>
      <h3>Ending</h3>
      <p>You can delete your account at any time from your account settings; this deletes your material and progress.
        We may close accounts that break these terms.</p>
      <h3>No warranty</h3>
      <p>EduAgent is provided "as is". To the extent the law allows, we aren't liable for indirect losses, and our total
        liability is limited to what you paid us in the 12 months before the claim.</p>
      <h3>Changes</h3>
      <p>We may update these terms. If a change is significant we'll tell you in the app or by email before it applies.</p>
    </Page>
  );
}

export function Privacy({ site }) {
  const co = site?.company || "EduAgent";
  return (
    <Page title="Privacy Policy" site={site}>
      <p>This explains what {co} collects when you use EduAgent, why, and your choices. We don't sell your data and we
        don't show ads.</p>
      <h3>What we collect</h3>
      <ul>
        <li><b>Account:</b> your name, email and a scrambled (hashed) version of your password. We never see your actual password.</li>
        <li><b>Your material:</b> notes, documents, photos and links you add, and the text taken from them.</li>
        <li><b>Learning data:</b> modules, topics, quiz answers and scores, lessons you've taken and your progress.</li>
        <li><b>Usage:</b> how much AI each feature used (to apply plan limits), and basic technical logs for security and fixing errors.</li>
        <li><b>Payments:</b> handled by our payment provider. We receive your plan and subscription status, never your card number.</li>
      </ul>
      <h3>How we use it</h3>
      <p>Only to run EduAgent for you: teach lessons, make quizzes, track progress, apply your plan, keep your account
        secure, answer support requests and send account emails (like password resets). We don't use your material to
        advertise to you.</p>
      <h3>Services that help us run EduAgent</h3>
      <ul>
        <li><b>Railway</b> hosts the app and database.</li>
        <li><b>Anthropic (Claude)</b> processes the parts of your material needed for AI lessons, chat and quizzes on paid
          plans and free trial lessons. Under Anthropic's commercial terms, this data isn't used to train their models
          by default. The Free plan's document lessons don't send anything to AI.</li>
        <li><b>Resend</b> sends account emails. <b>Lemon Squeezy</b> processes payments as the seller of record.</li>
        <li>If switched on: <b>Sentry</b> (error reports) and <b>Plausible</b> (privacy-friendly visit counts, no cookies).</li>
      </ul>
      <h3>Cookies</h3>
      <p>We use one essential cookie to keep you logged in. No advertising or tracking cookies.</p>
      <h3>How long we keep it</h3>
      <p>Until you delete your material or your account. Deleting your account removes your material, progress and
        usage history from our database straight away; backups roll over within 30 days.</p>
      <h3>Your rights</h3>
      <p>You can see and change your details in the app, delete any of your material, and delete your whole account at
        any time. You can also contact us to get a copy of your data, correct it or delete it, wherever you live.</p>
      <h3>Children</h3>
      <p>EduAgent is for people aged 13 and over. If you think a child under 13 has created an account, contact us and
        we'll delete it.</p>
      <h3>Security</h3>
      <p>Passwords are hashed, connections are encrypted (HTTPS), login sessions are protected cookies, and each
        account's material is private to that account.</p>
    </Page>
  );
}

export function Refunds({ site }) {
  const days = site?.refund_days || 7;
  return (
    <Page title="Refund Policy" site={site}>
      <h3>Cancel any time</h3>
      <p>You can cancel a paid plan whenever you like. You keep your plan until the end of the period you've paid for,
        then move to Free. Your notes and progress stay.</p>
      <h3>Refunds</h3>
      <p>If EduAgent isn't right for you, ask for a refund within <b>{days} days</b> of your first payment for a plan and
        you'll get your money back in full. After that, payments aren't refundable, but cancelling stops future charges.
        Yearly plans can be refunded within {days} days of purchase.</p>
      <p>If something went wrong (for example a double charge, or the service was down for a long time) contact us and
        we'll put it right.</p>
      <h3>How to ask</h3>
      <p>Use "Manage billing" on the Plans page, or contact us with the email on your account.</p>
    </Page>
  );
}
