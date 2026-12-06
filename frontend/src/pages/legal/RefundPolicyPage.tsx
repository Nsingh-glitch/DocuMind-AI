import { SITE_CONFIG } from "../../data/siteConfig";
import { PublicPageHeading, PublicPolicyCard } from "../../components/PublicPageLayout";

export function RefundPolicyPage() {
  return (
    <article className="public-page">
      <PublicPageHeading
        eyebrow="LEGAL"
        title="Refund and Cancellation Policy"
        description="Plan cancellations, refund eligibility, and processing times."
      />
      <PublicPolicyCard>
        <section>
          <h2>Free and paid plans</h2>
          <p>
            The free tier does not incur a subscription charge. Paid plans are
            billed according to the plan and billing interval presented at
            checkout. Any applicable taxes are shown before payment.
          </p>
        </section>
        <section>
          <h2>Cancel anytime</h2>
          <p>
            You can cancel a paid subscription at any time through your account
            billing controls or by contacting support. Cancellation prevents
            future renewals; your paid access normally remains available
            through the end of the current billing period. Cancellation does
            not automatically refund a payment already made.
          </p>
        </section>
        <section>
          <h2>Refund eligibility</h2>
          <p>
            You may request a refund within {SITE_CONFIG.refundWindowDays} days
            of the initial charge if the payment was duplicated, the paid
            service failed to become available, or the initial charge was made
            in error. Approved refund requests are returned to the original
            payment method.
          </p>
          <p>
            Renewal charges and partial billing periods are generally
            non-refundable except where required by applicable law or where a
            duplicate or failed charge occurred.
          </p>
        </section>
        <section>
          <h2>How to request a refund</h2>
          <p>
            Email{" "}
            <a className="text-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
              {SITE_CONFIG.supportEmail}
            </a>{" "}
            with the account email, transaction date, and a short description
            of the issue. Please do not include full payment-card details.
          </p>
          <p>
            We will review eligible requests and, once approved, initiate
            processing to the original payment method. Banks and payment
            providers typically take 5–7 business days to post the refund.
          </p>
        </section>
      </PublicPolicyCard>
    </article>
  );
}
