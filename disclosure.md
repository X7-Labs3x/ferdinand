To: security@recordingacademy.com
Cc: privacy@grammy.com
From: support@venteretorbullhead.com
Subject: Security notice - member portal password reset and MFA bypass
Date: 2026-12-11

To the Recording Academy security team,

We are reporting two issues in your member portal before any publication.
No member data is included in this message.

1. Unauthenticated password write by Academy ID
   POST /connect/interaction/runtime/navigateFlow accepts an Academy ID and a
   new password from an anonymous session. No reset token, no email ownership
   check, no current-password check. A valid ID returns interviewStatus
   STARTED; the same call with action FINISH writes the password.

   Academy IDs are public: members list them on LinkedIn, Facebook and
   Instagram. Anyone who knows an ID can set that member's password.

2. Login verification is not enforced server-side
   After the first factor, /verify is a browser redirect. The session still
   returns the member record:

   GET /webruntime/api/apex/execute?...method=getUserInfo
   GET /webruntime/api/services/data/v68.0/ui-api/records/<id>?fields=...
       -> email, phone, street, city, state, postal code, country,
          company, ContactId, AccountId, Voting_Access__c

3. Award database without authentication
   GET https://credits.recordingacademy.com/api/history/102 returns 526 rows
   for the 69th GRAMMY Awards, including category, nominee order, artist,
   title, label and full credit lines. No authentication is required.

4. Credit claim endpoint without authentication
   POST /api/creditclaim/ accepts a submission with no auth and no CSRF token.
   totalCost is supplied by the client.

We are not publishing the details, the affected accounts or any personal data.
We are asking for:

  a. a written acknowledgement within 72 hours;
  b. a remediation date for the password flow and for server-side MFA
     enforcement on the UI API;
  c. notification to affected members if the reset flow has been abused.

If we receive no response we will publish a technical write-up that includes
the reproduction steps above. The write-up will contain no personal data and
no working exploit for the password write.

We can provide a full reproduction recording to your team on request.

Regards,
Ferdinand
support@venteretorbullhead.com
