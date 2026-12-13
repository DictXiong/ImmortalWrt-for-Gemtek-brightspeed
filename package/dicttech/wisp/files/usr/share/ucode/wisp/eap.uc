// SPDX-License-Identifier: GPL-2.0-only
'use strict';

// A trust policy, an identity and its proof form one credential. A local
// override replaces the entire set. Never combine a preset password or
// client key with a server, CA or outer identity supplied by the editor.
const fields = [
	'eap_type', 'auth', 'identity', 'anonymous_identity', 'verify_server', 'domain_match',
	'ca_cert', 'password', 'client_cert', 'private_key', 'private_key_passwd'
];

function enterprise(encryption) {
	return encryption in ['wpa2', 'wpa3', 'wpa3-mixed'];
}

function from_options(section) {
	let profile = {};
	for (let k in fields)
		if (exists(section, k))
			profile[k] = section[k];
	// UCI stores flags as strings. Only an explicit zero disables verification.
	// Leave malformed values for validate() to reject, including empty strings.
	if (profile.verify_server === '0' || profile.verify_server === '1')
		profile.verify_server = profile.verify_server === '1';
	return length(profile) ? profile : null;
}

function describe(e) {
	let out = { eap_type: e.eap_type, auth: e.auth ?? '', verify_server: e.verify_server !== false };
	if (out.verify_server) {
		out.domain_match = e.domain_match;
		out.custom_ca = e.ca_cert != 'system';
	}
	return out;
}

function text(v) {
	return type(v) == 'string' && length(v) > 0 && length(v) <= 253 &&
		index(v, '\x00') < 0 && !match(v, /[[:cntrl:]]/);
}

function server(v) {
	if (!text(v) || index(v, '.') < 0 || match(v, /^[.0-9]+$/))
		return false;
	for (let label in split(v, '.'))
		if (!match(label, /^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/))
			return false;
	return true;
}

// UCI and the RPC carry the base64 of a complete file, never a filename.
// wpa_supplicant and its TLS backend perform the cryptographic checks.
function material(v, key) {
	if (type(v) != 'string' || length(v) > 16384 || length(v) < 80 ||
	    !match(v, /^[A-Za-z0-9+/]+={0,2}$/))
		return false;
	let bytes = b64dec(v);
	if (!bytes || b64enc(bytes) !== v)
		return false;
	if (ord(bytes, 0) == 0x30) {
		let len = ord(bytes, 1);
		if (len < 128)
			return len + 2 == length(bytes);
		if (len == 129)
			return ord(bytes, 2) + 3 == length(bytes);
		return len == 130 && 256 * ord(bytes, 2) + ord(bytes, 3) + 4 == length(bytes);
	}
	if (index(bytes, '\x00') >= 0)
		return false;
	let labels = key ? ['PRIVATE KEY', 'ENCRYPTED PRIVATE KEY', 'RSA PRIVATE KEY', 'EC PRIVATE KEY'] :
		['CERTIFICATE'];
	for (let label in labels)
		if (index(bytes, '-----BEGIN ' + label + '-----') == 0 &&
		    index(bytes, '-----END ' + label + '-----') > 0)
			return true;
	return false;
}

function validate(e) {
	if (type(e) != 'object')
		return 'eap_required';
	for (let k in e)
		if (!(k in fields))
			return 'invalid_eap';
	if (type(e.eap_type) != 'string' || !(e.eap_type in ['peap', 'ttls', 'tls']))
		return 'invalid_eap';
	if (exists(e, 'verify_server') && type(e.verify_server) != 'bool')
		return 'invalid_trust';
	if (e.verify_server === false) {
		if (exists(e, 'domain_match') || exists(e, 'ca_cert'))
			return 'invalid_trust';
	} else {
		if (!server(e.domain_match))
			return 'invalid_domain';
		if (e.ca_cert !== 'system' && !material(e.ca_cert, false))
			return 'invalid_ca';
	}
	if (!text(e.identity) || (exists(e, 'anonymous_identity') && !text(e.anonymous_identity)))
		return 'invalid_identity';
	if (e.eap_type == 'tls') {
		if (exists(e, 'auth') || exists(e, 'password'))
			return 'invalid_eap';
		if (!material(e.client_cert, false) || !material(e.private_key, true) ||
		    (exists(e, 'private_key_passwd') && !text(e.private_key_passwd)))
			return 'invalid_client';
	} else {
		if (exists(e, 'client_cert') || exists(e, 'private_key') || exists(e, 'private_key_passwd') ||
		    !(e.auth === 'MSCHAPV2' || (e.eap_type == 'ttls' && e.auth in ['PAP', 'EAP-MSCHAPV2'])))
			return 'invalid_eap';
		if (!text(e.password))
			return 'invalid_password';
	}
	return null;
}

// The supplicant runs in a jail. Embed certificates and keys in its
// protected configuration instead of mounting uploaded files or paths.
// Its blob reader uses a 256-byte line buffer. Include the trailing NUL
// required by the TLS library for PEM buffers, but not for DER.
function configure(e, append_raw, network_append) {
	if (validate(e))
		return null;
	let sta = { eap_type: e.eap_type, auth: e.auth };
	// Without ca_cert the supplicant does not authenticate the server.
	// Client credentials, including the EAP-TLS certificate, are independent.
	if (e.verify_server !== false)
		sta.domain_match = e.domain_match;
	for (let name in ['identity', 'anonymous_identity', 'password', 'private_key_passwd'])
		if (exists(e, name))
			network_append(name, hexenc(e[name]));
	for (let name in ['ca_cert', 'client_cert', 'private_key']) {
		let value = e[name];
		if (name == 'ca_cert' && value == 'system') {
			sta.ca_cert = '/etc/ssl/certs/ca-certificates.crt';
			continue;
		}
		if (!value)
			continue;
		let bytes = b64dec(value);
		if (ord(bytes, 0) == 0x2d)
			value = b64enc(bytes + '\x00');
		append_raw('blob-base64-wisp-' + name + '={');
		for (let i = 0; i < length(value); i += 64)
			append_raw(substr(value, i, 64));
		append_raw('}');
		sta[name] = 'blob://wisp-' + name;
	}
	return sta;
}

// Loaded on demand by wifi-scripts, which also runs without the WISP package.
return { enterprise, from_options, describe, validate, configure };
