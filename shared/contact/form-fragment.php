<?php /* Contact form fragment. Needs $token and $privacy_url. Colours come from CSS vars set by the page:
   --cf-fg --cf-muted --cf-line --cf-card --cf-field --cf-accent --cf-ok --cf-bad --cf-track --cf-knob --cf-knobfg */ ?>
<?php require_once __DIR__ . '/page-css.php'; if (!contact_css_external()) { echo '<style>', contact_css_form(), "</style>\n"; } elseif (!contact_css_has_shell()) { echo contact_css_link($GLOBALS['theme']), "\n"; } ?>
<form id="cf" class="cf" method="post" action="/contact.php" novalidate autocomplete="on">
  <input type="hidden" name="token" value="<?= htmlspecialchars($token, ENT_QUOTES) ?>">
  <input type="hidden" name="slide_ms" value="0">
  <input type="hidden" name="slide_moves" value="0">
  <input type="hidden" name="slide_path" value="">
  <div class="hp" aria-hidden="true"><label for="company">Company</label><input id="company" name="company" tabindex="-1" autocomplete="off"></div>

  <div class="f"><label for="name">Your name</label>
    <input id="name" name="name" required minlength="2" maxlength="120" pattern="[^&lt;&gt;]*" autocomplete="name"><p class="err" data-for="name"></p></div>
  <div class="f"><label for="email">Your email</label>
    <input id="email" name="email" type="email" required maxlength="254" autocomplete="email" inputmode="email"><p class="err" data-for="email"></p></div>
  <div class="f"><label for="subject">Subject</label>
    <input id="subject" name="subject" required minlength="2" maxlength="160" pattern="[^&lt;&gt;]*"><p class="err" data-for="subject"></p></div>
  <div class="f"><label for="message">Message</label>
    <textarea id="message" name="message" required minlength="10" maxlength="5000"></textarea><p class="err" data-for="message"></p></div>

  <p class="privacy-note">Plain text only: the characters &lt; and &gt; are removed as you type, and formatting or HTML is not accepted.</p>
  <p class="privacy-note">Your IP address, approximate location and browser details are sent with the message. See the <a href="<?= htmlspecialchars($privacy_url, ENT_QUOTES) ?>">privacy policy</a>.</p>

  <div class="slide" id="slide" aria-label="Slide to send">
    <div class="fill"></div>
    <div class="hint"><span class="txt">Slide to send</span><span class="chev">&rsaquo;&rsaquo;</span></div>
    <div class="knob" id="knob" role="button" tabindex="0" aria-describedby="kbdhint" aria-label="Slide to send. Drag to the right, or hold Space.">
      <svg viewBox="0 0 40 40" aria-hidden="true">
        <path class="shackle" d="M14 18v-4a6 6 0 0 1 12 0v4" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
        <rect x="10" y="18" width="20" height="15" rx="3.5" fill="currentColor"/>
        <circle cx="20" cy="24.5" r="2.4" fill="var(--cf-knob,var(--cf-accent,#0f172a))"/><rect x="18.9" y="25.5" width="2.2" height="5" rx=".8" fill="var(--cf-knob,var(--cf-accent,#0f172a))"/>
      </svg>
    </div>
  </div>
  <p class="kbd" id="kbdhint">Drag the lock all the way across to send. Keyboard: focus the lock and hold <kbd>Space</kbd>.</p>
  <div class="status" id="status" role="status" aria-live="polite"></div>
</form>
