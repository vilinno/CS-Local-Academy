#[cfg(not(windows))]
use std::collections::HashMap;
#[cfg(not(windows))]
use std::sync::{Arc, Mutex};

#[derive(Clone, Default)]
pub struct CredentialStore {
    #[cfg(not(windows))]
    fallback: Arc<Mutex<HashMap<String, String>>>,
}

impl CredentialStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn write(&self, provider_id: &str, secret: &str) -> Result<(), String> {
        validate_provider_id(provider_id)?;
        #[cfg(windows)]
        {
            windows_store::write(provider_id, secret)?;
        }
        #[cfg(not(windows))]
        {
            let mut values = self
                .fallback
                .lock()
                .map_err(|_| "credential lock poisoned")?;
            values.insert(provider_id.to_string(), secret.to_string());
        }
        Ok(())
    }

    pub fn read(&self, provider_id: &str) -> Result<String, String> {
        validate_provider_id(provider_id)?;
        #[cfg(windows)]
        {
            return windows_store::read(provider_id);
        }
        #[cfg(not(windows))]
        {
            let values = self
                .fallback
                .lock()
                .map_err(|_| "credential lock poisoned")?;
            values
                .get(provider_id)
                .cloned()
                .ok_or_else(|| "credential not found".to_string())
        }
    }

    pub fn delete(&self, provider_id: &str) -> Result<(), String> {
        validate_provider_id(provider_id)?;
        #[cfg(windows)]
        {
            windows_store::delete(provider_id)?;
        }
        #[cfg(not(windows))]
        {
            let mut values = self
                .fallback
                .lock()
                .map_err(|_| "credential lock poisoned")?;
            values.remove(provider_id);
        }
        Ok(())
    }
}

fn validate_provider_id(value: &str) -> Result<(), String> {
    if value.is_empty()
        || !value.chars().all(|character| {
            character.is_ascii_lowercase()
                || character.is_ascii_digit()
                || ".-_".contains(character)
        })
    {
        return Err("invalid provider id".to_string());
    }
    Ok(())
}

#[cfg(windows)]
mod windows_store {
    use std::ptr::null_mut;
    use windows_sys::Win32::Security::Credentials::{
        CredDeleteW, CredReadW, CredWriteW, CREDENTIALW, CRED_PERSIST_LOCAL_MACHINE,
        CRED_TYPE_GENERIC,
    };

    fn target(provider_id: &str) -> Vec<u16> {
        format!("CSAcademyLocal/provider/{provider_id}")
            .encode_utf16()
            .chain([0])
            .collect()
    }

    pub fn write(provider_id: &str, secret: &str) -> Result<(), String> {
        let target_name = target(provider_id);
        let mut blob = secret.as_bytes().to_vec();
        let credential = CREDENTIALW {
            Flags: 0,
            Type: CRED_TYPE_GENERIC,
            TargetName: target_name.as_ptr() as *mut u16,
            Comment: null_mut(),
            LastWritten: windows_sys::Win32::Foundation::FILETIME {
                dwHighDateTime: 0,
                dwLowDateTime: 0,
            },
            CredentialBlobSize: blob.len() as u32,
            CredentialBlob: blob.as_mut_ptr(),
            Persist: CRED_PERSIST_LOCAL_MACHINE,
            AttributeCount: 0,
            Attributes: null_mut(),
            TargetAlias: null_mut(),
            UserName: null_mut(),
        };
        let success = unsafe { CredWriteW(&credential, 0) };
        blob.fill(0);
        if success == 0 {
            Err(format!("CredWriteW failed: {}", unsafe {
                windows_sys::Win32::Foundation::GetLastError()
            }))
        } else {
            Ok(())
        }
    }

    pub fn read(provider_id: &str) -> Result<String, String> {
        let target_name = target(provider_id);
        let mut credential: *mut CREDENTIALW = null_mut();
        let success =
            unsafe { CredReadW(target_name.as_ptr(), CRED_TYPE_GENERIC, 0, &mut credential) };
        if success == 0 || credential.is_null() {
            return Err("credential not found".to_string());
        }
        let value = unsafe {
            let item = &*credential;
            let bytes =
                std::slice::from_raw_parts(item.CredentialBlob, item.CredentialBlobSize as usize);
            String::from_utf8(bytes.to_vec()).map_err(|_| "credential is not UTF-8".to_string())
        };
        unsafe { windows_sys::Win32::Security::Credentials::CredFree(credential as *const _) };
        value
    }

    pub fn delete(provider_id: &str) -> Result<(), String> {
        let target_name = target(provider_id);
        let success = unsafe { CredDeleteW(target_name.as_ptr(), CRED_TYPE_GENERIC, 0) };
        if success == 0 {
            Err("credential delete failed".to_string())
        } else {
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::CredentialStore;

    #[test]
    fn credential_store_round_trip_and_delete() {
        let provider_id = format!(
            "m0-test-{}-{:016x}",
            std::process::id(),
            rand::random::<u64>()
        );
        let secret = "m0-credential-probe";
        let store = CredentialStore::new();
        let result = (|| -> Result<(), String> {
            store.write(&provider_id, secret)?;
            if store.read(&provider_id)? != secret {
                return Err("credential round trip mismatch".to_string());
            }
            Ok(())
        })();
        let cleanup = store.delete(&provider_id);

        result.expect("credential round trip failed");
        cleanup.expect("credential cleanup failed");
        assert!(store.read(&provider_id).is_err());
    }
}
