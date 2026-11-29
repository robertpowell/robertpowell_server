<?php /* Privacy policy body. Needs $contact_url. Wrapped by the including page. */ ?>
<article class="card">
  <h2>In short</h2>
  <p>This site sets no cookies and runs no third-party analytics or tracking scripts. Like every web server it keeps an access log, and if you use the contact form or reveal the contact email address, some details about where the request came from are kept, together with any message, so it can be answered. That is all.</p>

  <h2>What is collected, and for how long</h2>
  <table>
    <tr><th>Data</th><th>When</th><th>Kept for</th></tr>
    <tr><td>IP address</td><td>Every request</td><td rowspan="5">Up to 3 years</td></tr>
    <tr><td>Browser and device details (the user-agent string)</td><td>Every request</td></tr>
    <tr><td>Approximate location derived from the IP address (country, region, town and postal area)</td><td>Every request, and with each contact message</td></tr>
    <tr><td>Pages visited, time of visit, referring page, response status</td><td>Every request</td></tr>
    <tr><td>The full request, including anything typed into a form</td><td>When the site blocks a request or the request fails</td></tr>
    <tr><td>Contact messages: your name, email address, subject and message text, together with the details above at the time of sending, your browser's preferred language, the name of your internet provider, an estimated map position for your area, and how the slide-to-send control was moved</td><td>When you use the contact form</td><td>Up to 7 years</td></tr>
    <tr><td>The same details as a contact message, without the message</td><td>When you slide to reveal the contact email address and QR code</td><td>Up to 7 years</td></tr>
  </table>
  <p>Access-log data is retained for a period of up to 3 years for usability and performance purposes: understanding how the site is used, keeping it fast, and diagnosing faults and abuse. A daily summary of visits, including IP addresses and approximate locations, is emailed to the site owner. Contact messages are retained so that correspondence can be answered and referred back to. The server is backed up every night, and a deleted record can remain in a backup for up to 6 months.</p>

  <h2>Why this is lawful</h2>
  <p>Under UK data protection law the basis for keeping access logs and abuse records is legitimate interests: running a secure, working website. The basis for handling a contact message is that you asked for a reply. Nothing here is used for advertising, profiling or automated decisions, and nothing is sold or shared for others' marketing.</p>

  <h2>Who else sees it</h2>
  <ul>
    <li><strong>Location lookup.</strong> An IP address is turned into an approximate place (a town, region and country estimate) on this server. The address is not sent to anyone else for this.</li>
    <li><strong>Email.</strong> Contact messages, notices that the contact email address was revealed and the daily summary of visits are delivered to a mailbox at a third-party email provider, whose servers include ones in the United States. The email carries the details listed above, and the copy in the mailbox is kept until it is deleted.</li>
    <li><strong>Hosting.</strong> The site runs on a server hosted by a third-party provider in the United Kingdom.</li>
    <li><strong>Backups.</strong> An encrypted copy of the server is stored each night with a third-party storage provider in the European Union. The provider cannot read it.</li>
    <li><strong>Abuse prevention.</strong> Addresses that probe or attack the site are blocked automatically for between one hour and one year, and the record of blocks is kept for up to 3 years. Visitors from some countries are refused. An attacking address may be reported to the network it came from.</li>
  </ul>

  <h2>Your rights</h2>
  <p>You can ask what is held about you, ask for it to be corrected or deleted, or object to it being kept. Use the <a href="<?= htmlspecialchars($contact_url, ENT_QUOTES) ?>">contact form</a>; you will get a reply from the address that handles this site.</p>

  <h2>Contact form specifics</h2>
  <p>The form uses a slide-to-send control and rate limits instead of a third-party CAPTCHA, so nothing about you is sent to a CAPTCHA provider. A short-lived token is embedded in the page to confirm the message came from the form; it is not a cookie and it identifies the page load, not you. Your email address is used only to reply to you.</p>

  <p class="muted">Last updated 29 November 2026.</p>
</article>
