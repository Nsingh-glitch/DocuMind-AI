import { SITE_CONFIG } from "../../data/siteConfig";
import { PublicPageHeading, PublicPolicyCard } from "../../components/PublicPageLayout";

export function PrivacyPage() {
  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="LEGAL"
        title="Privacy Policy"
        description={`How ${SITE_CONFIG.companyName} handles information when you use ${SITE_CONFIG.appName}.`}
      />
      <PublicPolicyCard>
        <section>
          <h2>Information we collect</h2>
          <p>
            We process account details such as your name and email address,
            workspace and billing records, usage and diagnostic information,
            and the documents, prompts, and settings you choose to provide.
          </p>
        </section>
        <section>
          <h2>Uploaded documents and safeguards</h2>
          <p>
            We process uploaded documents to provide search, chat, extraction,
            comparison, and knowledge-base features. We use safeguards such as
            encrypted connections and access controls to protect content.
            Encryption at rest depends on the storage configuration used by the
            deployment. Access is limited to what is needed to operate and
            support the service.
          </p>
        </section>
        <section>
          <h2>Third-party services</h2>
          <p>
            If you connect Google Drive or Notion, we use the authorization and
            content you permit to import and synchronize selected material. AI
            features may send relevant prompts and document excerpts to Google
            AI services to generate responses or structured output. These
            providers process information under their own terms and privacy
            policies.
          </p>
        </section>
        <section>
          <h2>Cookies and authentication</h2>
          <p>
            We use essential browser storage and authentication tokens to keep
            you signed in, protect your session, and remember necessary
            preferences. Do not share your credentials or access tokens. We do
            not use advertising cookies to track you across unrelated sites.
          </p>
        </section>
        <section>
          <h2>How we use information</h2>
          <p>
            Information is used to provide and maintain the service, process
            payments, secure accounts, troubleshoot issues, respond to
            requests, and meet legal obligations. We do not sell your uploaded
            documents or personal information.
          </p>
        </section>
        <section>
          <h2>Retention and deletion</h2>
          <p>
            You may request access, correction, or deletion of your account and
            associated data by contacting us. We will process deletion
            requests subject to legal, security, and accounting requirements.
            Disconnecting an integration stops future synchronization;
            imported copies may remain until you delete them from your
            workspace.
          </p>
        </section>
        <section>
          <h2>Contact</h2>
          <p>
            For privacy questions or requests, email{" "}
            <a className="text-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
              {SITE_CONFIG.supportEmail}
            </a>. Our location is {SITE_CONFIG.location}.
          </p>
        </section>
      </PublicPolicyCard>
    </article>
  );
}
