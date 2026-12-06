import { useState, type FormEvent } from "react";
import { SITE_CONFIG } from "../../data/siteConfig";
import { PublicPageHeading } from "../../components/PublicPageLayout";

export function ContactPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [confirmation, setConfirmation] = useState("");

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const subject = encodeURIComponent(`DocuMind AI support request from ${name}`);
    const body = encodeURIComponent(
      `Name: ${name}\nReply-to: ${email}\n\n${message}`,
    );
    setConfirmation("Your email app should open with your message ready to send.");
    window.open(
      `mailto:${SITE_CONFIG.supportEmail}?subject=${subject}&body=${body}`,
      "_blank",
      "noopener,noreferrer",
    );
  };

  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="SUPPORT"
        title="Contact Us"
        description="Reach our support team and we’ll get back to you as soon as we can."
      />
      <div className="public-contact-grid">
        <section className="panel public-contact-card">
          <h2>Email support</h2>
          <p><a className="text-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>{SITE_CONFIG.supportEmail}</a></p>
        </section>
        <section className="panel public-contact-card">
          <h2>Response time</h2>
          <p>We aim to respond within 24–48 business hours.</p>
        </section>
        <section className="panel public-contact-card">
          <h2>Location</h2>
          <p>{SITE_CONFIG.location}</p>
        </section>
      </div>
      <p>Send us a message using the form and your email app will open with the details filled in.</p>
      <form className="panel public-contact-form" onSubmit={submit}>
        <label>
          Name
          <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={120} autoComplete="name" />
        </label>
        <label>
          Email
          <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={254} autoComplete="email" />
        </label>
        <label>
          Message
          <textarea value={message} onChange={(event) => setMessage(event.target.value)} required maxLength={4000} />
        </label>
        <button type="submit" className="primary-button">Prepare email</button>
      </form>
      {confirmation && <div className="public-contact-toast" role="status">{confirmation}</div>}
    </article>
  );
}
