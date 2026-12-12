module.exports = {
  async rewrites() {
    const localApi = process.env.KHABRI_LOCAL_API_URL;
    return localApi ? [{ source: '/api/:path*', destination: localApi + '/api/:path*' }] : [];
  },
};
