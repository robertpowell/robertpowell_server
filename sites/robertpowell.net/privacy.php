<?php
require_once 'check_allowed_ip.php';
if (checkAllowedIP($_SERVER['REMOTE_ADDR']) == 0) {
    http_response_code(403);
    // The 403 short-circuits before header.php, so send the baseline CSP here.
    // Apache cannot supply it: this response is PHP at URI '/', not a .html path.
    header("Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'");
    include('403.html');
    exit;
}
include ('header.php');
?>

<div id="main" class="container text-justify">
    <div class="col col-sm-1"></div>
    <div class="col col-sm-10" style="margin-left: auto; margin-right: auto">
        <h3><i class="fal fa-lock-alt"></i> Privacy Policy</h3>
        <p>This policy applies from 29th November 2026 - Version 2.0</p>
        <p>This Privacy Policy describes what information I collect when you visit this website or contact me through it, why I collect it and how long I keep it. It is written to comply with UK data protection law (UK GDPR and the Data Protection Act 2018).</p>

        <h3><i class="fal fa-notes-medical"></i> In Short</h3>
        <p>This site sets no cookies and uses no third-party analytics, advertising or tracking scripts. I keep a record of visits to the site, and if you use the contact form I keep your message and some details about where it came from so that I can reply.</p>

        <h3><i class="fal fa-notes-medical"></i> Information I Collect</h3>
        <p><strong>When you visit.</strong> The site records your IP address, your browser, device and operating system, an approximate location worked out from the IP address (country, town and postcode district, never more precise), the page you viewed, the time, and the page that referred you.</p>
        <p><strong>When you use the contact form.</strong> I receive your name, email address, subject and message, together with the visit details above at the time you sent it. The form also records how the slide-to-send control was moved, which is how it tells a person from an automated sender.</p>

        <h3><i class="fal fa-notes-medical"></i> How Long I Keep It</h3>
        <p>Visit records and contact messages are kept for up to 7 years, so that I can understand how the site is used, keep it secure, and refer back to correspondence.</p>

        <h3><i class="fal fa-notes-medical"></i> Why I Collect It</h3>
        <p>The legal basis for keeping visit records is my legitimate interest in running a secure, working website. The basis for handling a contact message is that you asked for a reply. I do not use this information for advertising, profiling or automated decisions, and I do not sell it or share it for anyone else's marketing.</p>

        <h3><i class="fal fa-notes-medical"></i> Who Else Sees It</h3>
        <ul>
            <li>Location. Your approximate location is looked up on this server. Your IP address is not sent to anyone else for this.</li>
            <li>Email. Contact messages are delivered to my mailbox at a third-party email provider. The copy in my mailbox is kept until I delete it.</li>
            <li>Hosting. The site runs on a server rented from a third-party provider in the United Kingdom.</li>
            <li>Abuse prevention. Addresses that probe or attack the site are blocked automatically, and visitors from some countries are refused.</li>
        </ul>

        <h3><i class="fal fa-notes-medical"></i> Your Rights</h3>
        <p>You can ask what I hold about you, ask for it to be corrected or deleted, or object to it being kept. Use the <a href="contact.php">contact form</a> to do so. You also have the right to complain to the UK data protection regulator.</p>

        <h3><i class="fal fa-envelope"></i> How to Contact Me</h3>
        <p>For the purposes of data protection law I, Robert Powell, am the data controller of the information collected on this website. Please use the <a href="contact.php">contact form</a> or the telephone number above.</p>
    </div>
    <div class="col col-sm-1"></div>
    <?php
    // this event added to allow stats to work correctly
    $event="PageVisit";
    include ('footer.php');
    // tracking goes after this comment
    // ROP-348 (2026-11-06): send the finished page first; tracking (DeviceDetector, GeoLite2, MySQL) runs after the response.
    if (function_exists('fastcgi_finish_request')) { fastcgi_finish_request(); }
    include ('track.php');
    ?>
