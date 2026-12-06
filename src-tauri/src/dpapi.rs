//! Windows DPAPI data protection wrapper (`CryptProtectData` / `CryptUnprotectData`).

#[cfg(windows)]
mod win_impl {
    use std::ptr;
    use windows_sys::Win32::Foundation::LocalFree;
    use windows_sys::Win32::Security::Cryptography::{
        CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
    };

    pub fn protect(data: &[u8]) -> Result<Vec<u8>, String> {
        let mut input = CRYPT_INTEGER_BLOB {
            cbData: u32::try_from(data.len()).map_err(|_| "Data too large".to_string())?,
            pbData: data.as_ptr() as *mut u8,
        };
        let mut output = CRYPT_INTEGER_BLOB {
            cbData: 0,
            pbData: ptr::null_mut(),
        };
        let ok = unsafe {
            CryptProtectData(
                &mut input,
                ptr::null(),
                ptr::null_mut(),
                ptr::null_mut(),
                ptr::null_mut(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output,
            )
        };
        if ok == 0 {
            return Err("Windows DPAPI CryptProtectData 失败".to_string());
        }
        let result = unsafe {
            let slice = std::slice::from_raw_parts(output.pbData, output.cbData as usize);
            let vec = slice.to_vec();
            LocalFree(output.pbData as _);
            vec
        };
        Ok(result)
    }

    pub fn unprotect(data: &[u8]) -> Result<Vec<u8>, String> {
        let mut input = CRYPT_INTEGER_BLOB {
            cbData: u32::try_from(data.len()).map_err(|_| "Data too large".to_string())?,
            pbData: data.as_ptr() as *mut u8,
        };
        let mut output = CRYPT_INTEGER_BLOB {
            cbData: 0,
            pbData: ptr::null_mut(),
        };
        let ok = unsafe {
            CryptUnprotectData(
                &mut input,
                ptr::null_mut(),
                ptr::null_mut(),
                ptr::null_mut(),
                ptr::null_mut(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output,
            )
        };
        if ok == 0 {
            return Err("Windows DPAPI CryptUnprotectData 失败".to_string());
        }
        let result = unsafe {
            let slice = std::slice::from_raw_parts(output.pbData, output.cbData as usize);
            let vec = slice.to_vec();
            LocalFree(output.pbData as _);
            vec
        };
        Ok(result)
    }
}

#[cfg(not(windows))]
mod win_impl {
    pub fn protect(data: &[u8]) -> Result<Vec<u8>, String> {
        Ok(data.to_vec())
    }
    pub fn unprotect(data: &[u8]) -> Result<Vec<u8>, String> {
        Ok(data.to_vec())
    }
}

pub fn protect(data: &[u8]) -> Result<Vec<u8>, String> {
    win_impl::protect(data)
}

pub fn unprotect(data: &[u8]) -> Result<Vec<u8>, String> {
    win_impl::unprotect(data)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dpapi_round_trip() {
        let secret = b"{\"username\":\"2025000001\",\"password\":\"demo_secret\"}";
        let enc = protect(secret).expect("protect failed");
        assert_ne!(enc, secret);
        let dec = unprotect(&enc).expect("unprotect failed");
        assert_eq!(dec, secret);
    }
}
