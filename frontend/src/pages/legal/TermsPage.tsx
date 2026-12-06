import { Link } from "react-router-dom";
import { SITE_CONFIG } from "../../data/siteConfig";
import { PublicPageHeading, PublicPolicyCard } from "../../components/PublicPageLayout";

export function TermsPage() {
  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="LEGAL"
        title="Terms and Conditions"
        description={`Terms for using ${SITE_CONFIG.appName} and its document intelligence features.`}
      />
      <PublicPolicyCard>
        <p>
          By creating an account or using the service, you agree to these
          Terms.
        </p>
        <section>
          <h2>Accounts and responsibility</h2>
          <p>
            Keep your account information accurate and protect your sign-in
            credentials. You are responsible for activity under your account and
            for ensuring that people you invite are authorized to access your
            workspace.
          </p>
        </section>
        <section>
          <h2>Acceptable use</h2>
          <p>
            Use the service only where lawful and only with documents and data
            you are permitted to process. Do not misuse the service, interfere
            with its operation, attempt unauthorized access, or upload content
            that violates another person&apos;s rights.
          </p>
        </section>
        <section>
          <h2>AI-generated output</h2>
          <p>
            AI responses, extractions, summaries, and comparisons can be
            incomplete or incorrect. Review outputs and cited source material
            before relying on them; they are informational aids, not
            professional advice or a substitute for independent judgment.
          </p>
        </section>
        <section>
          <h2>Subscriptions and billing</h2>
          <p>
            Some features may require a paid subscription. Plan pricing,
            billing intervals, and applicable taxes are shown at checkout.
            Paid subscriptions renew according to the selected billing
            interval until cancelled. You may cancel at any time; cancellation
            stops future renewals, while access continues through the current
            paid period unless stated otherwise.
          </p>
          <p>
            Refund requests are governed by our{" "}
            <Link className="text-link" to="/refund-policy">Refund and Cancellation Policy</Link>.
          </p>
        </section>
        <section>
          <h2>Your content and intellectual property</h2>
          <p>
            You retain your rights to content you upload. You grant us
            permission to host and process that content only as needed to
            provide, secure, and improve the service. The service, branding,
            and software remain the property of {SITE_CONFIG.companyName} or
            its licensors.
          </p>
        </section>
        <section>
          <h2>Termination</h2>
          <p>
            You may stop using the service and request account or data deletion
            at any time. We may suspend or terminate access if needed to
            protect the service, comply with law, or address a material breach
            of these Terms.
          </p>
        </section>
        <section>
          <h2>Governing law</h2>
          <p>
            These Terms are governed by the laws of India. Subject to
            applicable law, courts located in New Delhi, India will have
            jurisdiction over disputes arising from these Terms.
          </p>
        </section>
        <section>
          <h2>Contact</h2>
          <p>
            Questions about these Terms? Contact{" "}
            <a className="text-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
              {SITE_CONFIG.supportEmail}
            </a>.
          </p>
        </section>
      </PublicPolicyCard>
    </article>
  );
}
