module.exports = {
  async rewrites() {
    const localApi = process.env.KHABRI_LOCAL_API_URL;
    return localApi ? [{ source: '/api/archive', destination: localApi + '/api/archive' }] : [];
  },
};
