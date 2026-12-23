<?php
/**
 * Check if IP is from Allowed Countries
 *
 * Checks if IP is from: US, UK, EU members, Canada, Switzerland,
 * Australia, Norway, New Zealand, Iceland, and Japan.
 * Also whitelists specific IPs (the updown.io monitoring nodes and RP's home).
 *
 * If the country cannot be established (the address is not in the database, or the
 * database itself is unusable), the visitor is refused: it fails CLOSED (see
 * checkAllowedIP below; RoPo, 23 Dec 2026, ROP-429).
 * The lookup is local (GeoLite2 on this box); no visitor data leaves the server.
 *
 * Usage (index.php, contact.php, privacy.php):
 *   if (checkAllowedIP($_SERVER['REMOTE_ADDR']) == 0) {
 *       // Not from an allowed country: answer 403 with 403.html
 *   }
 */

/**
 * Check if an IP address is from an allowed country
 *
 * @param string $ip The IP address to check
 * @return int Returns 1 if allowed country, 0 if not
 */
function checkAllowedIP($ip) {
    // Validate IP address
    if (!filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE)) {
        return 0;
    }

    // Whitelisted IPs bypass the country check: the updown.io monitoring nodes, v4 and v6,
    // as listed live at https://updown.io/api/nodes (checked 23 Dec 2026, ROP-428: Montreal
    // retired, Toronto added), and RP's home.
    $whitelistedIPs = [
        '102.212.60.78',          // updown.io - Cape Town, South Africa
        '2c0f:c40:4003:4::2',     // updown.io - Cape Town, South Africa
        '178.63.21.176',          // updown.io - Falkenstein, Germany
        '2a01:4f8:141:441a::2',   // updown.io - Falkenstein, Germany
        '104.238.159.87',         // updown.io - Frankfurt, Germany
        '2001:19f0:6c01:145::1',  // updown.io - Frankfurt, Germany
        '135.181.102.135',        // updown.io - Helsinki, Finland
        '2a01:4f9:c010:d5f9::1',  // updown.io - Helsinki, Finland
        '45.32.74.41',            // updown.io - Los Angeles, US
        '2001:19f0:6001:2c6::1',  // updown.io - Los Angeles, US
        '104.238.136.194',        // updown.io - Miami, US
        '2001:19f0:9002:11a::1',  // updown.io - Miami, US
        '91.121.222.175',         // updown.io - Roubaix, France
        '2001:41d0:2:85af::1',    // updown.io - Roubaix, France
        '45.32.107.181',          // updown.io - Singapore
        '2001:19f0:4400:402e::1', // updown.io - Singapore
        '45.63.29.207',           // updown.io - Sydney, Australia
        '2001:19f0:5801:1d8::1',  // updown.io - Sydney, Australia
        '45.76.104.117',          // updown.io - Tokyo, Japan
        '2001:19f0:7001:45a::1',  // updown.io - Tokyo, Japan
        '172.105.96.222',         // updown.io - Toronto, Canada
        '2600:3c04:e001:37f::1',  // updown.io - Toronto, Canada
        '81.103.25.79',           // RP home - always allow
    ];
    if (in_array($ip, $whitelistedIPs)) {
        return 1;
    }

    // Check cache first
    $cachedResult = getAllowedIPCache($ip);
    if ($cachedResult !== null) {
        return $cachedResult;
    }

    // Try to get country code
    $countryCode = getIPCountryCode($ip);

    // FAIL CLOSED (RoPo, 23 Dec 2026, ROP-429): a visitor whose country cannot be
    // established is refused, as ropo.uk's Apache and both boxes' nftables already do.
    //  - '' = the address is not in the database: an ordinary refusal, cached like any
    //    other decision (nftables already drops most such addresses before PHP).
    //  - null = the database itself is missing or unreadable, so EVERY visitor is refused.
    //    That used to be the reason for failing open: the updown.io nodes are whitelisted
    //    above and never reach this line, so they cannot see such an outage. Now
    //    /usr/local/bin/visit-tracking-check.py looks up a known address through this same
    //    library every hour and emails RoPo when the database cannot answer. Not cached,
    //    so the pages recover the moment the database does.
    if ($countryCode === null) {
        error_log("check_allowed_ip: country database unusable (lookup for {$ip}) - failing CLOSED with 403");
        return 0;
    }
    if (trim($countryCode) === '') {
        saveAllowedIPCache($ip, 0);
        return 0;
    }

    // Lookup succeeded, so this is a real allow/deny decision on a known country
    $isAllowed = isCountryAllowed($countryCode) ? 1 : 0;

    // Cache the result
    saveAllowedIPCache($ip, $isAllowed);

    return $isAllowed;
}

/**
 * Check if country code is in allowed list
 *
 * @param string|null $countryCode Two-letter country code
 * @return bool True if allowed, false otherwise
 */
function isCountryAllowed($countryCode) {
    // Return false if country code is null or empty
    if ($countryCode === null || $countryCode === '' || trim($countryCode) === '') {
        return false;
    }

    // Allowed countries: US, UK, EU, CA, CH, AU, NO, NZ, IS, JP
    $allowedCountries = [
        'AT', // Austria
        'BE', // Belgium
        'BG', // Bulgaria
        'CZ', // Czech Republic
        'DE', // Germany
        'DK', // Denmark
        'EE', // Estonia
        'ES', // Spain
        'FI', // Finland
        'FR', // France
        'GB', // United Kingdom
        'GR', // Greece
        'HR', // Croatia
        'HU', // Hungary
        'IE', // Ireland
        'IT', // Italy
        'LT', // Lithuania
        'LU', // Luxembourg
        'LV', // Latvia
        'MT', // Malta
        'NL', // Netherlands
        'PL', // Poland
        'PT', // Portugal
        'RO', // Romania
        'SE', // Sweden
        'SI', // Slovenia
        'SK', // Slovakia
        'US', // United States
        'CA', // Canada
        'CH', // Switzerland
        'AU', // Australia
        'NO', // Norway
        'NZ', // New Zealand
        'IS', // Iceland
        'JP', // Japan
    ];

    return in_array(strtoupper($countryCode), $allowedCountries);
}

/**
 * Get country code from the GeoLite2 database on this box (ROP-341; was ip-api.com).
 * The visitor's address is never sent anywhere.
 *
 * @param string $ip The IP address
 * @return string|null Country code, '' when the address is not in the database, null when the database is unusable
 */
function getIPCountryCode($ip) {
    require_once '/var/www/shared/contact/geo-local.php';
    return \GeoLocal\country($ip);
}

/**
 * Get cached IP result
 *
 * @param string $ip The IP address
 * @return int|null Returns 1, 0, or null if not cached
 */
function getAllowedIPCache($ip) {
    $cacheDir = __DIR__ . '/cache';
    if (!is_dir($cacheDir)) {
        return null;
    }

    $cacheFile = $cacheDir . '/' . md5($ip) . '_allowed.cache';

    if (file_exists($cacheFile)) {
        $cacheData = json_decode(file_get_contents($cacheFile), true);

        if ($cacheData && isset($cacheData['expires']) && $cacheData['expires'] > time()) {
            return (int)$cacheData['isAllowed'];
        }
    }

    return null;
}

/**
 * Save IP result to cache
 *
 * @param string $ip The IP address
 * @param int $isAllowed 1 for allowed, 0 for not allowed
 */
function saveAllowedIPCache($ip, $isAllowed) {
    $cacheDir = __DIR__ . '/cache';
    if (!is_dir($cacheDir)) {
        mkdir($cacheDir, 0755, true);
    }

    $cacheFile = $cacheDir . '/' . md5($ip) . '_allowed.cache';
    $cacheData = [
        'ip' => $ip,
        'isAllowed' => $isAllowed,
        'expires' => time() + 86400, // 24 hours
        'cached_at' => date('Y-m-d H:i:s')
    ];

    file_put_contents($cacheFile, json_encode($cacheData));
}

/**
 * Get list of allowed country codes
 *
 * @return array Array of allowed country codes
 */
function getAllowedCountries() {
    return [
        'AT', 'BE', 'BG', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR',
        'GB', 'GR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU', 'LV', 'MT',
        'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK', 'US', 'CA', 'CH',
        'AU', 'NO', 'NZ', 'IS', 'JP'
    ];
}
