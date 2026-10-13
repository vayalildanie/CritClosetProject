import scrapy
import json
import re


class CriterionClosetPicksSpider(scrapy.Spider):
    name = "criterion_closet_picks"
    allowed_domains = ["criterion.com"]
    start_urls = ["https://www.criterion.com/closet-picks/search"]
    
    def __init__(self):
        self.closet_picks_data = {}
    
    def parse(self, response):
        # Extract all closet pick rows
        rows = response.css('.all-closet-picks-table-row')
        
        for row in rows:
            # Extract the interview name
            name_element = row.css('.all-closet-picks-table-data-text.all-closet-picks-table-data-name::text').get()
            if name_element:
                # Clean the name - remove everything after the first apostrophe
                name_parts = name_element.split("'")
                clean_name = name_parts[0] + "'" if len(name_parts) > 1 else name_parts[0]
                clean_name = clean_name.strip()
                
                # Extract the date
                date_element = row.css('.all-closet-picks-table-data-text.all-closet-picks-table-data-filmed-on::text').get()
                date = date_element.strip() if date_element else "Date not found"
                
                # Extract the shop link from @click attribute
                onclick_attr = row.css('::attr(onclick)').get()
                shop_link = "Link not found"
                
                if onclick_attr:
                    # Parse the onclick attribute to extract the URL path
                    # Looking for pattern like "window.location.href = '/shop/collection/865-judd-apatow-s-closet-picks'"
                    match = re.search(r"window\.location\.href\s*=\s*['\"]([^'\"]+)['\"]", onclick_attr)
                    if match:
                        relative_path = match.group(1)
                        shop_link = f"https://www.criterion.com{relative_path}"
                
                # Store in dictionary
                self.closet_picks_data[clean_name] = {
                    "date": date,
                    "link": shop_link
                }
                
                self.logger.info(f"Extracted: {clean_name} - {date} - {shop_link}")
        
        # Check for pagination or additional pages
        # Look for next page link or load more functionality
        next_page = response.css('.pagination .next::attr(href)').get()
        if next_page:
            yield response.follow(next_page, self.parse)
        
        # If this is the final page or no pagination, yield the complete data
        if not next_page:
            yield {
                'closet_picks_complete_data': self.closet_picks_data,
                'total_entries': len(self.closet_picks_data)
            }
    
    def closed(self, reason):
        # Save the complete dictionary to a JSON file when spider closes
        filename = 'criterion_closet_picks.json'
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(self.closet_picks_data, f, indent=2, ensure_ascii=False)
        self.logger.info(f"Saved {len(self.closet_picks_data)} closet picks to {filename}")


# Alternative version using CrawlSpider if you want to follow additional links
class CriterionClosetPicksCrawlSpider(scrapy.spiders.CrawlSpider):
    name = "criterion_closet_picks_crawl"
    allowed_domains = ["criterion.com"]
    start_urls = ["https://www.criterion.com/closet-picks/search"]
    
    rules = (
        # Follow pagination links if they exist
        scrapy.spiders.Rule(
            scrapy.linkextractors.LinkExtractor(
                allow=(r'/closet-picks/search\?page=\d+',)
            ),
            callback='parse_closet_picks',
            follow=True
        ),
    )
    
    def __init__(self):
        super().__init__()
        self.closet_picks_data = {}
    
    def parse_start_url(self, response):
        return self.parse_closet_picks(response)
    
    def parse_closet_picks(self, response):
        # Same parsing logic as the basic spider
        rows = response.css('.all-closet-picks-table-row')
        
        for row in rows:
            name_element = row.css('.all-closet-picks-table-data-text.all-closet-picks-table-data-name::text').get()
            if name_element:
                name_parts = name_element.split("'")
                clean_name = name_parts[0] + "'" if len(name_parts) > 1 else name_parts[0]
                clean_name = clean_name.strip()
                
                date_element = row.css('.all-closet-picks-table-data-text.all-closet-picks-table-data-filmed-on::text').get()
                date = date_element.strip() if date_element else "Date not found"
                
                onclick_attr = row.css('::attr(onclick)').get()
                shop_link = "Link not found"
                
                if onclick_attr:
                    match = re.search(r"window\.location\.href\s*=\s*['\"]([^'\"]+)['\"]", onclick_attr)
                    if match:
                        relative_path = match.group(1)
                        shop_link = f"https://www.criterion.com{relative_path}"
                
                self.closet_picks_data[clean_name] = {
                    "date": date,
                    "link": shop_link
                }
                
                self.logger.info(f"Extracted: {clean_name} - {date} - {shop_link}")
        
        return {
            'page_data': dict(self.closet_picks_data),
            'entries_on_page': len(rows)
        }
    
    def closed(self, reason):
        filename = 'criterion_closet_picks_crawl.json'
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(self.closet_picks_data, f, indent=2, ensure_ascii=False)
        self.logger.info(f"Saved {len(self.closet_picks_data)} closet picks to {filename}")


# Usage instructions:
"""
To run this spider, save it as criterion_spider.py and run:

1. Basic spider (recommended for this use case):
   scrapy crawl criterion_closet_picks -o output.json

2. CrawlSpider version (if pagination exists):
   scrapy crawl criterion_closet_picks_crawl -o output.json

The spider will:
- Extract all entries with class "all-closet-picks-table-row"
- Clean interview names by removing text after the first apostrophe
- Extract dates from the specified class
- Parse onclick attributes to get shop collection URLs
- Save results to both the specified output file and a separate JSON file
- Handle potential pagination automatically

Settings you might want to add to settings.py:
DOWNLOAD_DELAY = 1  # Be respectful to the server
RANDOMIZE_DOWNLOAD_DELAY = 0.5
USER_AGENT = 'criterion-scraper (+http://www.yourdomain.com)'
ROBOTSTXT_OBEY = True  # Respect robots.txt
"""