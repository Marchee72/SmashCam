using System.ComponentModel.DataAnnotations;

namespace SmashCam.LocalBackend.Models
{
    public class Match
    {
        [Key]
        public string Id { get; set; } = Guid.NewGuid().ToString();
        public DateTime StartTime { get; set; } = DateTime.UtcNow;
        public DateTime? EndTime { get; set; }
        public string Status { get; set; } = "RECORDING"; // RECORDING, PROCESSING, COMPLETED
        public string? HighlightUrl { get; set; }
    }
}
