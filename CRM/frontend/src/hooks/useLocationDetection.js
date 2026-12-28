import { tr } from '../translate';
import { useEffect, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import { locationAPI } from '../services/api';

const emptyLocation = {
  state_id: '', state_name: '', district_id: '', taluka_id: '', mandal_id: '',
  gram_panchayat_id: '', corporation_id: '', municipality_id: '', address: '', pincode: ''
};

export default function useLocationDetection(setForm) {
  const latest = useRef(0);
  const [gettingGPS, setGettingGPS] = useState(false);
  useEffect(() => () => { latest.current++; }, []);

  function changeLocation(fields) {
    latest.current++;
    setGettingGPS(false);
    setForm(prev => ({ ...prev, ...fields }));
  }

  async function pin(latitude, longitude, address = '') {
    const request = ++latest.current;
    setGettingGPS(true);
    setForm(prev => ({ ...prev, ...emptyLocation, latitude, longitude, address }));
    try {
      const result = await locationAPI.resolveGPSLocation(latitude, longitude);
      if (request !== latest.current) return;
      setForm(prev => ({ ...prev, ...result, address: result.address || address }));
      if (result.district_id) toast.success(tr('Location captured'));
      else toast(tr('Please check the address and select the district manually.'));
    } catch {
      if (request === latest.current) toast.error(tr('Location lookup failed. Please enter the address manually.'));
    } finally {
      if (request === latest.current) setGettingGPS(false);
    }
  }

  function getGPS() {
    if (!navigator.geolocation) return toast.error(tr('GPS not available on this device'));
    const request = ++latest.current;
    setGettingGPS(true);
    const locate = precise => navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        if (request === latest.current) pin(coords.latitude, coords.longitude);
      },
      error => {
        if (request !== latest.current) return;
        if (precise && error.code !== 1) return locate(false);
        setGettingGPS(false);
        toast.error(tr(error.code === 1 ? 'Location access denied. Please enter your location manually.' : 'Could not get location. Please enter manually.'));
      },
      { enableHighAccuracy: precise, maximumAge: 0, timeout: 12000 }
    );
    locate(true);
  }
  return { gettingGPS, getGPS, pin, changeLocation };
}
