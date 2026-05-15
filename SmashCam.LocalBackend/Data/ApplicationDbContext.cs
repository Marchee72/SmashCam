using Microsoft.EntityFrameworkCore;
using SmashCam.LocalBackend.Models;

namespace SmashCam.LocalBackend.Data
{
    public class ApplicationDbContext : DbContext
    {
        public ApplicationDbContext(DbContextOptions<ApplicationDbContext> options) : base(options) { }

        public DbSet<Match> Matches { get; set; }
    }
}
